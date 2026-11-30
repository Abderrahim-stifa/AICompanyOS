"""Bank reconciliation: import statement lines and match them to the books.

Streamlit-free. A bank line is signed (positive = money in, negative = out) and
is matched 1:1 to a payment, a refund or a stand-alone ledger entry. Matching
requires exactly equal amounts and currency; differences such as bank fees are
booked as their own ledger entry (``book_line``) and then matched.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from .database import Database, _audit, _money
from .permissions import requires
from .validator import CURRENCIES, ValidationError, clean_currency, clean_text

MAX_IMPORT_ROWS = 5000
MAX_IMPORT_CHARS = 2_000_000
MAX_DATE_GAP_DAYS = 45

_COLUMN_ALIASES = {
    "date": {"date", "التاريخ", "تاريخ", "booking date", "value date", "date operation"},
    "description": {"description", "details", "libellé", "libelle", "الوصف", "البيان", "narrative"},
    "amount": {"amount", "المبلغ", "montant"},
    "debit": {"debit", "مدين", "débit", "withdrawal"},
    "credit": {"credit", "دائن", "crédit", "deposit"},
    "reference": {"reference", "ref", "المرجع", "référence", "transaction id"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---- parsing -------------------------------------------------------------------
def parse_date(value: str) -> str:
    """Accept YYYY-MM-DD or day-first DD/MM/YYYY (or DD-MM-YYYY); reject anything else."""
    text = (value or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        year, month, day = (int(g) for g in m.groups())
        return date(year, month, day).isoformat()
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", text)
    if m:
        day, month, year = (int(g) for g in m.groups())
        return date(year, month, day).isoformat()
    raise ValueError(f"unsupported date: {value!r} (use YYYY-MM-DD or DD/MM/YYYY)")


def parse_amount(value: str) -> Decimal:
    """Parse '1,234.56', '1.234,56', '1 234,56', '(100.00)' and '-5' into a Decimal."""
    text = (value or "").strip().replace(" ", "").replace(" ", "")
    if not text:
        raise ValueError("empty amount")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.startswith("-"):
        negative, text = True, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    if not re.fullmatch(r"[\d.,]+", text):
        raise ValueError(f"invalid amount: {value!r}")
    last_comma, last_dot = text.rfind(","), text.rfind(".")
    if last_comma != -1 and last_dot != -1:
        decimal_sep = "," if last_comma > last_dot else "."
    elif last_comma != -1:
        decimal_sep = "," if len(text) - last_comma - 1 in (1, 2) and text.count(",") == 1 else None
    elif last_dot != -1:
        decimal_sep = "." if len(text) - last_dot - 1 in (1, 2) and text.count(".") == 1 else None
    else:
        decimal_sep = None
    if decimal_sep:
        integer, _, fraction = text.rpartition(decimal_sep)
        text = re.sub(r"[.,]", "", integer) + "." + fraction
    else:
        text = re.sub(r"[.,]", "", text)
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"invalid amount: {value!r}") from None
    amount = _money(amount)
    return -amount if negative else amount


def _map_columns(header: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, name in enumerate(header):
        key = name.strip().lower()
        for canonical, aliases in _COLUMN_ALIASES.items():
            if key in aliases and canonical not in mapping:
                mapping[canonical] = index
    if "date" not in mapping:
        raise ValidationError("عمود التاريخ (date) غير موجود في الملف")
    if "amount" not in mapping and not ({"debit", "credit"} & set(mapping)):
        raise ValidationError("يلزم عمود المبلغ (amount) أو عمودا مدين/دائن (debit/credit)")
    return mapping


def _fingerprint(line_date: str, cents: int, currency: str, description: str,
                 reference: str, occurrence: int) -> str:
    raw = "|".join([line_date, str(cents), currency, re.sub(r"\s+", " ", description).lower(),
                    reference.lower(), str(occurrence)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_statement(text: str, currency: str) -> list[dict]:
    """Parse CSV text into normalized lines or raise ValidationError listing every bad row."""
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("ملف الكشف فارغ")
    if len(text) > MAX_IMPORT_CHARS:
        raise ValidationError("ملف الكشف كبير جداً")
    currency = clean_currency(currency)
    text = text.lstrip("﻿")
    # The header line has no amounts, so its delimiter counts are unambiguous.
    header_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max((",", ";", "\t"), key=header_line.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [r for r in rows if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        raise ValidationError("الكشف لا يحتوي على أسطر")
    if len(rows) - 1 > MAX_IMPORT_ROWS:
        raise ValidationError(f"الحد الأقصى {MAX_IMPORT_ROWS} سطراً في الملف الواحد")
    columns = _map_columns(rows[0])

    def cell(row: list[str], name: str) -> str:
        index = columns.get(name)
        return row[index].strip() if index is not None and index < len(row) else ""

    lines, errors, seen = [], [], {}
    for number, row in enumerate(rows[1:], start=2):
        try:
            line_date = parse_date(cell(row, "date"))
            if "amount" in columns and cell(row, "amount"):
                amount = parse_amount(cell(row, "amount"))
            else:
                credit = parse_amount(cell(row, "credit")) if cell(row, "credit") else Decimal("0")
                debit = parse_amount(cell(row, "debit")) if cell(row, "debit") else Decimal("0")
                amount = abs(credit) - abs(debit)
            if amount == 0:
                raise ValueError("amount must not be zero")
            description = cell(row, "description")[:300]
            reference = cell(row, "reference")[:100]
        except ValueError as exc:
            errors.append(f"السطر {number}: {exc}")
            continue
        base = (line_date, int(amount * 100), currency, description, reference)
        seen[base] = seen.get(base, 0) + 1
        lines.append({
            "line_date": line_date, "description": description, "amount": float(amount),
            "currency": currency, "reference": reference or None,
            "fingerprint": _fingerprint(*base, seen[base]),
        })
    if errors:
        shown = errors[:10] + ([f"... و{len(errors) - 10} أخطاء أخرى"] if len(errors) > 10 else [])
        raise ValidationError("لم يُستورد شيء بسبب أخطاء:\n" + "\n".join(shown))
    return lines


def _cents(value) -> int:
    return int((_money(value) * 100).to_integral_value())


def _day_gap(a: str, b: str) -> int:
    return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)


class ReconciliationStore:
    def __init__(self, db: Database):
        self.db = db

    # ---- import ----
    @requires("finance.write")
    def import_statement(self, text: str, currency: str, actor: str = "system") -> dict:
        lines = parse_statement(text, currency)
        batch_id = uuid.uuid4().hex[:12]
        imported = skipped = 0
        now = _now()
        with self.db.connect(immediate=True) as conn:
            for line in lines:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO bank_lines
                       (batch_id, line_date, description, amount, currency, reference,
                        fingerprint, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (batch_id, line["line_date"], line["description"], line["amount"],
                     line["currency"], line["reference"], line["fingerprint"], now),
                )
                if cur.rowcount:
                    imported += 1
                else:
                    skipped += 1
            _audit(conn, "IMPORT", "BANK_LINE", None, actor,
                   f"Imported {imported} bank lines ({skipped} duplicates skipped), batch {batch_id}",
                   new={"batch_id": batch_id, "imported": imported, "skipped": skipped})
        return {"batch_id": batch_id, "imported": imported, "skipped_duplicates": skipped}

    # ---- reads ----
    def list_lines(self, status: str | None = None, batch_id: str | None = None,
                   limit: int = 500) -> list[dict]:
        if status not in (None, "unmatched", "matched", "ignored"):
            raise ValueError("invalid status filter")
        query, params = "SELECT * FROM bank_lines WHERE 1=1", []
        if status:
            query += " AND status = ?"
            params.append(status)
        if batch_id:
            query += " AND batch_id = ?"
            params.append(batch_id)
        query += " ORDER BY line_date DESC, id DESC LIMIT ?"
        params.append(max(1, min(int(limit), 5000)))
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(query, params)]

    def get_line(self, line_id: int) -> dict:
        with self.db.connect() as conn:
            return dict(self._line(conn, line_id))

    @staticmethod
    def _line(conn, line_id: int):
        row = conn.execute("SELECT * FROM bank_lines WHERE id = ?", (line_id,)).fetchone()
        if row is None:
            raise LookupError(f"bank line #{line_id} not found")
        return row

    # ---- candidates ----
    def _candidates(self, conn, line) -> list[dict]:
        """Unmatched books items with exactly the same amount and currency."""
        wanted = _cents(abs(line["amount"]))
        incoming = line["amount"] > 0
        found: list[dict] = []

        def consider(kind, target_id, amount, currency, when, reference, label):
            if currency == line["currency"] and _cents(amount) == wanted:
                found.append({"kind": kind, "id": target_id, "amount": float(amount),
                              "date": when, "reference": reference or "", "label": label})

        if incoming:
            for r in conn.execute(
                """SELECT p.id, p.amount, p.currency, p.payment_date, p.reference, i.invoice_number
                   FROM payments p JOIN invoices i ON i.id = p.invoice_id
                   WHERE p.id NOT IN (SELECT payment_id FROM bank_lines WHERE payment_id IS NOT NULL)"""
            ):
                consider("payment", r["id"], r["amount"], r["currency"], r["payment_date"],
                         r["reference"], f"دفعة {r['invoice_number']}")
        else:
            for r in conn.execute(
                """SELECT r.id, r.amount, r.refund_date, r.reference, i.currency, i.invoice_number
                   FROM refunds r JOIN payments p ON p.id = r.payment_id
                   JOIN invoices i ON i.id = p.invoice_id
                   WHERE r.id NOT IN (SELECT refund_id FROM bank_lines WHERE refund_id IS NOT NULL)"""
            ):
                consider("refund", r["id"], r["amount"], r["currency"], r["refund_date"],
                         r["reference"], f"إرجاع {r['invoice_number']}")
        kind = "income" if incoming else "expense"
        for r in conn.execute(
            """SELECT id, amount, currency, created_at, note FROM ledger
               WHERE kind = ?
                 AND id NOT IN (SELECT ledger_id FROM payments WHERE ledger_id IS NOT NULL)
                 AND id NOT IN (SELECT ledger_id FROM refunds WHERE ledger_id IS NOT NULL)
                 AND id NOT IN (SELECT ledger_id FROM bank_lines WHERE ledger_id IS NOT NULL)""",
            (kind,),
        ):
            consider("ledger", r["id"], r["amount"], r["currency"], r["created_at"][:10],
                     "", f"قيد {r['note'] or '#' + str(r['id'])}")
        return found

    def suggest_matches(self, line_id: int) -> list[dict]:
        """Candidates ranked by evidence; far-away dates are dropped unless references agree."""
        with self.db.connect() as conn:
            line = self._line(conn, line_id)
            if line["status"] != "unmatched":
                return []
            candidates = self._candidates(conn, line)
        ref = (line["reference"] or "").strip().lower()
        ranked = []
        for item in candidates:
            gap = _day_gap(line["line_date"], item["date"])
            ref_match = bool(ref) and ref == item["reference"].strip().lower()
            if gap > MAX_DATE_GAP_DAYS and not ref_match:
                continue
            score = 50 + (40 if ref_match else 0) + (20 if gap <= 3 else 10 if gap <= 10 else 0)
            ranked.append({**item, "score": score, "day_gap": gap, "reference_match": ref_match})
        return sorted(ranked, key=lambda c: (-c["score"], c["day_gap"], c["id"]))

    # ---- matching ----
    @requires("finance.write")
    def confirm_match(self, line_id: int, kind: str, target_id: int, actor: str = "system") -> dict:
        if kind not in ("payment", "refund", "ledger"):
            raise ValidationError("kind must be payment, refund or ledger")
        with self.db.connect(immediate=True) as conn:
            line = self._line(conn, line_id)
            if line["status"] != "unmatched":
                raise ValidationError("هذا السطر مسوّى أو متجاهل بالفعل")
            if not any(c["kind"] == kind and c["id"] == target_id
                       for c in self._candidates(conn, line)):
                raise ValidationError(
                    "لا يوجد بند غير مسوّى بنفس المبلغ والعملة والاتجاه بهذا المعرّف"
                )
            return self._apply_match(conn, line, kind, target_id, actor)

    def _apply_match(self, conn, line, kind: str, target_id: int, actor: str) -> dict:
        column = {"payment": "payment_id", "refund": "refund_id", "ledger": "ledger_id"}[kind]
        old = dict(line)
        conn.execute(
            f"""UPDATE bank_lines SET status = 'matched', {column} = ?, matched_at = ?,
                       matched_by = ? WHERE id = ?""",
            (target_id, _now(), actor, line["id"]),
        )
        new = dict(self._line(conn, line["id"]))
        _audit(conn, "MATCH", "BANK_LINE", line["id"], actor,
               f"Matched to {kind} #{target_id}", old=old, new=new)
        return new

    @requires("finance.write")
    def auto_match(self, actor: str = "system") -> dict:
        """Match only unambiguous lines: a unique amount match backed by reference or date."""
        matched = 0
        with self.db.connect(immediate=True) as conn:
            lines = conn.execute(
                "SELECT * FROM bank_lines WHERE status = 'unmatched' ORDER BY line_date, id"
            ).fetchall()
            for line in lines:
                candidates = self._candidates(conn, line)
                ref = (line["reference"] or "").strip().lower()
                pick = None
                by_reference = [c for c in candidates
                                if ref and ref == c["reference"].strip().lower()]
                if len(by_reference) == 1:
                    pick = by_reference[0]
                elif len(candidates) == 1 and _day_gap(line["line_date"], candidates[0]["date"]) <= 3:
                    pick = candidates[0]
                if pick:
                    self._apply_match(conn, line, pick["kind"], pick["id"], actor)
                    matched += 1
            remaining = conn.execute(
                "SELECT COUNT(*) FROM bank_lines WHERE status = 'unmatched'"
            ).fetchone()[0]
        return {"matched": matched, "still_unmatched": remaining}

    @requires("finance.write")
    def unmatch(self, line_id: int, actor: str = "system") -> dict:
        with self.db.connect(immediate=True) as conn:
            line = self._line(conn, line_id)
            if line["status"] != "matched":
                raise ValidationError("السطر غير مسوّى")
            old = dict(line)
            conn.execute(
                """UPDATE bank_lines SET status = 'unmatched', payment_id = NULL, refund_id = NULL,
                          ledger_id = NULL, matched_at = NULL, matched_by = NULL WHERE id = ?""",
                (line_id,),
            )
            new = dict(self._line(conn, line_id))
            _audit(conn, "UNMATCH", "BANK_LINE", line_id, actor, "Match removed", old=old, new=new)
        return new

    @requires("finance.write")
    def ignore_line(self, line_id: int, note: str, actor: str = "system") -> dict:
        note = clean_text(note, "note", max_len=300)
        with self.db.connect(immediate=True) as conn:
            line = self._line(conn, line_id)
            if line["status"] != "unmatched":
                raise ValidationError("يمكن تجاهل الأسطر غير المسوّاة فقط")
            old = dict(line)
            conn.execute("UPDATE bank_lines SET status = 'ignored', note = ?, matched_at = ?, "
                         "matched_by = ? WHERE id = ?", (note, _now(), actor, line_id))
            new = dict(self._line(conn, line_id))
            _audit(conn, "IGNORE", "BANK_LINE", line_id, actor, note, old=old, new=new)
        return new

    @requires("finance.write")
    def unignore_line(self, line_id: int, actor: str = "system") -> dict:
        with self.db.connect(immediate=True) as conn:
            line = self._line(conn, line_id)
            if line["status"] != "ignored":
                raise ValidationError("السطر غير متجاهل")
            old = dict(line)
            conn.execute("UPDATE bank_lines SET status = 'unmatched', note = '', matched_at = NULL, "
                         "matched_by = NULL WHERE id = ?", (line_id,))
            new = dict(self._line(conn, line_id))
            _audit(conn, "UNIGNORE", "BANK_LINE", line_id, actor, "Ignore removed", old=old, new=new)
        return new

    @requires("finance.write")
    def book_line(self, line_id: int, note: str, actor: str = "system") -> dict:
        """Record a ledger entry for a bank-only line (fees, interest) and match it, atomically."""
        note = clean_text(note, "note", max_len=300)
        with self.db.connect(immediate=True) as conn:
            line = self._line(conn, line_id)
            if line["status"] != "unmatched":
                raise ValidationError("يمكن قيد الأسطر غير المسوّاة فقط")
            if line["currency"] not in CURRENCIES:
                raise ValidationError("عملة غير مدعومة")
            kind = "income" if line["amount"] > 0 else "expense"
            cur = conn.execute(
                """INSERT INTO ledger (task_id, kind, amount, currency, note, created_at)
                   VALUES (NULL, ?, ?, ?, ?, ?)""",
                (kind, abs(line["amount"]), line["currency"], f"{note} (بنك)",
                 f"{line['line_date']}T00:00:00+00:00"),
            )
            ledger_row = dict(conn.execute("SELECT * FROM ledger WHERE id = ?",
                                           (cur.lastrowid,)).fetchone())
            _audit(conn, "CREATE", "LEDGER", cur.lastrowid, actor,
                   f"Booked from bank line #{line_id}", new=ledger_row)
            return self._apply_match(conn, line, "ledger", cur.lastrowid, actor)

    # ---- reporting ----
    def summary(self) -> dict:
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT status, currency,
                          COUNT(*) AS lines,
                          SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END) AS money_in,
                          SUM(CASE WHEN amount < 0 THEN -amount ELSE 0 END) AS money_out
                   FROM bank_lines GROUP BY status, currency ORDER BY status, currency"""
            ).fetchall()
        return {"groups": [
            {"status": r["status"], "currency": r["currency"], "lines": r["lines"],
             "money_in": float(_money(r["money_in"] or 0)),
             "money_out": float(_money(r["money_out"] or 0))}
            for r in rows
        ]}

    def unreconciled_book_items(self, start_date: str, end_date: str) -> list[dict]:
        """Books items in the period with no bank line yet (e.g. cheques not yet cleared)."""
        for label, value in (("start_date", start_date), ("end_date", end_date)):
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError):
                raise ValueError(f"{label} must use YYYY-MM-DD format") from None
        if start_date > end_date:
            raise ValueError("start_date must not be after end_date")
        items: list[dict] = []
        with self.db.connect() as conn:
            for r in conn.execute(
                """SELECT p.id, p.amount, p.currency, p.payment_date AS day, i.invoice_number
                   FROM payments p JOIN invoices i ON i.id = p.invoice_id
                   WHERE p.payment_date BETWEEN ? AND ?
                     AND p.id NOT IN (SELECT payment_id FROM bank_lines WHERE payment_id IS NOT NULL)""",
                (start_date, end_date),
            ):
                items.append({"kind": "payment", "id": r["id"], "date": r["day"],
                              "amount": r["amount"], "currency": r["currency"],
                              "label": f"دفعة {r['invoice_number']}"})
            for r in conn.execute(
                """SELECT r.id, r.amount, i.currency, r.refund_date AS day, i.invoice_number
                   FROM refunds r JOIN payments p ON p.id = r.payment_id
                   JOIN invoices i ON i.id = p.invoice_id
                   WHERE r.refund_date BETWEEN ? AND ?
                     AND r.id NOT IN (SELECT refund_id FROM bank_lines WHERE refund_id IS NOT NULL)""",
                (start_date, end_date),
            ):
                items.append({"kind": "refund", "id": r["id"], "date": r["day"],
                              "amount": -r["amount"], "currency": r["currency"],
                              "label": f"إرجاع {r['invoice_number']}"})
            for r in conn.execute(
                """SELECT id, kind, amount, currency, substr(created_at, 1, 10) AS day, note
                   FROM ledger
                   WHERE substr(created_at, 1, 10) BETWEEN ? AND ?
                     AND id NOT IN (SELECT ledger_id FROM payments WHERE ledger_id IS NOT NULL)
                     AND id NOT IN (SELECT ledger_id FROM refunds WHERE ledger_id IS NOT NULL)
                     AND id NOT IN (SELECT ledger_id FROM bank_lines WHERE ledger_id IS NOT NULL)""",
                (start_date, end_date),
            ):
                signed = r["amount"] if r["kind"] == "income" else -r["amount"]
                items.append({"kind": "ledger", "id": r["id"], "date": r["day"],
                              "amount": signed, "currency": r["currency"],
                              "label": f"قيد {r['note'] or '#' + str(r['id'])}"})
        return sorted(items, key=lambda i: (i["date"], i["kind"], i["id"]))
