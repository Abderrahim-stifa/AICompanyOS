"""Task intake queue: collect candidate paid tasks, screen them, require human approval.

Streamlit-free and offline: items are pasted or imported from CSV by a person. The
module never contacts external sites and never runs work. Risk screening is a
transparent keyword heuristic that only *advises* the reviewer; a human decides.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .database import Database, _audit, _money
from .permissions import requires
from .smart_agent import SmartTaskAnalyzer, _normalize
from .text_match import has_word
from .validator import ValidationError, clean_currency, clean_text

MAX_IMPORT_ROWS = 500
MAX_IMPORT_CHARS = 1_000_000

# (flag code, Arabic explanation, keywords). Advisory only.
RISK_RULES = (
    ("academic_dishonesty", "قد يكون غشاً أكاديمياً (واجب/بحث يُسلَّم باسم غيرك)",
     ("homework", "assignment for me", "do my exam", "do my thesis", "حل واجب", "حل الواجب",
      "كتابة بحث تخرج", "حل اختبار", "exam answers")),
    ("fake_content", "محتوى مزيف أو مضلل (تقييمات/تعليقات/متابعون)",
     ("fake review", "write reviews", "تقييمات وهمية", "متابعين", "followers", "bots", "likes")),
    ("account_abuse", "إنشاء حسابات أو تجاوز التحقق باسم آخرين",
     ("create accounts", "verified account", "sms verification", "bypass", "إنشاء حسابات",
      "تخطي التحقق", "حسابات جاهزة")),
    ("security_abuse", "اختراق أو وصول غير مصرح به",
     ("hack", "crack", "keylogger", "ddos", "اختراق", "تهكير", "كسر حماية")),
    ("regulated_or_adult", "محتوى مقيّد قانونياً (قمار/بالغين/أدوية)",
     ("gambling", "casino", "betting", "adult", "قمار", "مراهنات", "للكبار")),
    ("payment_risk", "طلب دفع مسبق أو بيانات مالية/كلمات مرور",
     ("send money first", "advance fee", "password", "otp", "ادفع اولا", "كلمة المرور", "رمز التحقق")),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def screen_risks(text: str) -> list[dict]:
    """Return the advisory risk flags triggered by ``text``."""
    normalized = _normalize(text)
    flags = []
    for code, reason, words in RISK_RULES:
        hit = next((w for w in words if has_word(normalized, _normalize(w))), None)
        if hit:
            flags.append({"code": code, "reason": reason, "matched": hit})
    return flags


def fit_score(category: str, price: float | None, flags: list[dict]) -> int:
    """0-100: a recognised category, a stated price and a clean screen all add confidence."""
    score = (30 if category != "general" else 0) + (30 if price else 0) + (0 if flags else 40)
    return score


def _fingerprint(source: str, url: str, title: str, price) -> str:
    key = url.strip().lower() or re.sub(r"\s+", " ", title).strip().lower()
    raw = "|".join([source.strip().lower(), key, "" if price is None else str(price)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _clean_price(value) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        raise ValidationError("السعر غير صالح") from None
    if not amount.is_finite() or amount < 0 or amount > Decimal("10000000"):
        raise ValidationError("السعر يجب أن يكون بين 0 و10,000,000")
    return float(_money(amount))


def _clean_url(value) -> str:
    url = (value or "").strip()
    if url and not re.fullmatch(r"https?://[^\s<>\"']{1,500}", url, flags=re.IGNORECASE):
        raise ValidationError("الرابط يجب أن يبدأ بـ http:// أو https://")
    return url


def normalize_item(data: dict, default_currency: str = "USD") -> dict:
    if not isinstance(data, dict):
        raise ValidationError("item must be an object")
    title = clean_text(data.get("title"), "title", max_len=200)
    description = clean_text(data.get("description"), "description", required=False, max_len=4000)
    source = clean_text(data.get("source"), "source", required=False, max_len=100)
    price = _clean_price(data.get("price"))
    currency = clean_currency(data.get("currency") or default_currency)
    url = _clean_url(data.get("url"))
    analysis = SmartTaskAnalyzer.analyze_and_classify(f"{title} {description}")
    flags = screen_risks(f"{title} {description}")
    return {
        "source": source, "title": title, "description": description, "url": url,
        "offered_price": price, "currency": currency,
        "category": analysis["category"], "priority": analysis["priority"],
        "fit_score": fit_score(analysis["category"], price, flags),
        "risk_flags": flags,
        "fingerprint": _fingerprint(source, url, title, price),
    }


def parse_csv(text: str, default_currency: str = "USD") -> list[dict]:
    """Normalize every row or raise one ValidationError listing all bad rows."""
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("الملف فارغ")
    if len(text) > MAX_IMPORT_CHARS:
        raise ValidationError("الملف كبير جداً")
    text = text.lstrip("﻿")
    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max((",", ";", "\t"), key=header.count)
    rows = [r for r in csv.DictReader(io.StringIO(text), delimiter=delimiter)]
    if not rows:
        raise ValidationError("لا توجد أسطر في الملف")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValidationError(f"الحد الأقصى {MAX_IMPORT_ROWS} سطراً")
    aliases = {"title": ("title", "العنوان", "titre"), "description": ("description", "الوصف"),
               "price": ("price", "السعر", "budget", "prix"), "currency": ("currency", "العملة"),
               "url": ("url", "link", "الرابط"), "source": ("source", "المصدر")}
    items, errors = [], []
    for number, row in enumerate(rows, start=2):
        lowered = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
        data = {field: next((lowered[a] for a in names if a in lowered), "")
                for field, names in aliases.items()}
        try:
            items.append(normalize_item(data, default_currency))
        except ValidationError as exc:
            errors.append(f"السطر {number}: {exc}")
    if errors:
        shown = errors[:10] + ([f"... و{len(errors) - 10} أخطاء أخرى"] if len(errors) > 10 else [])
        raise ValidationError("لم يُستورد شيء بسبب أخطاء:\n" + "\n".join(shown))
    return items


def _public(row) -> dict:
    item = dict(row)
    item["risk_flags"] = json.loads(item["risk_flags"] or "[]")
    return item


class IntakeStore:
    def __init__(self, db: Database, default_currency: str = "USD"):
        self.db = db
        self.default_currency = default_currency

    # ---- writes ----
    def _insert(self, conn, item: dict) -> bool:
        cur = conn.execute(
            """INSERT OR IGNORE INTO intake_items
               (source, title, description, url, offered_price, currency, category, priority,
                fit_score, risk_flags, fingerprint, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (item["source"], item["title"], item["description"], item["url"],
             item["offered_price"], item["currency"], item["category"], item["priority"],
             item["fit_score"], json.dumps(item["risk_flags"], ensure_ascii=False),
             item["fingerprint"], _now()),
        )
        return bool(cur.rowcount)

    @requires("intake.write")
    def add_item(self, data: dict, actor: str = "system") -> dict:
        item = normalize_item(data, self.default_currency)
        with self.db.connect(immediate=True) as conn:
            if not self._insert(conn, item):
                raise ValidationError("هذا العنصر موجود في الطابور بالفعل")
            row = _public(conn.execute("SELECT * FROM intake_items WHERE fingerprint = ?",
                                       (item["fingerprint"],)).fetchone())
            _audit(conn, "CREATE", "INTAKE", row["id"], actor, f"Queued: {row['title']}", new=row)
        return row

    @requires("intake.write")
    def import_csv(self, text: str, actor: str = "system") -> dict:
        items = parse_csv(text, self.default_currency)
        added = skipped = 0
        with self.db.connect(immediate=True) as conn:
            for item in items:
                if self._insert(conn, item):
                    added += 1
                else:
                    skipped += 1
            _audit(conn, "IMPORT", "INTAKE", None, actor,
                   f"Imported {added} intake items ({skipped} duplicates skipped)",
                   new={"added": added, "skipped": skipped})
        return {"added": added, "skipped_duplicates": skipped}

    def _transition(self, item_id: int, allowed: tuple, status: str, actor: str,
                    action: str, note: str = "") -> dict:
        with self.db.connect(immediate=True) as conn:
            old = self._row(conn, item_id)
            if old["status"] not in allowed:
                raise ValidationError(f"لا يمكن تنفيذ ذلك على عنصر حالته '{old['status']}'")
            conn.execute(
                "UPDATE intake_items SET status = ?, decision_note = ?, reviewed_at = ?, "
                "reviewed_by = ? WHERE id = ?", (status, note, _now(), actor, item_id))
            new = _public(self._row(conn, item_id))
            _audit(conn, action, "INTAKE", item_id, actor, note or action,
                   old=_public(old), new=new)
        return new

    @requires("intake.write")
    def approve(self, item_id: int, note: str = "", actor: str = "system",
                acknowledge_risks: bool = False) -> dict:
        item = self.get_item(item_id)
        if item["risk_flags"] and not acknowledge_risks:
            raise ValidationError("العنصر عليه علامات مخاطر؛ أكّد مراجعتها صراحةً قبل الموافقة")
        note = clean_text(note, "note", required=False, max_len=300)
        return self._transition(item_id, ("pending", "rejected"), "approved", actor, "APPROVE", note)

    @requires("intake.write")
    def reject(self, item_id: int, note: str, actor: str = "system") -> dict:
        note = clean_text(note, "note", max_len=300)
        return self._transition(item_id, ("pending", "approved"), "rejected", actor, "REJECT", note)

    @requires("tasks.write")
    def convert_to_task(self, item_id: int, add_task, actor: str = "system") -> dict:
        """Create the real task from an approved item. ``add_task`` is Company.add_task_analyzed."""
        with self.db.connect(immediate=True) as conn:
            row = self._row(conn, item_id)
            if row["status"] != "approved":
                raise ValidationError("يجب الموافقة على العنصر قبل تحويله إلى مهمة")
            conn.execute("UPDATE intake_items SET status = 'converted' WHERE id = ?", (item_id,))
        try:
            task = add_task({
                "title": row["title"], "description": row["description"],
                "source": row["source"] or "intake", "category": row["category"],
                "price": row["offered_price"] or 0, "currency": row["currency"],
                "priority": row["priority"],
            }, user_name=actor)
        except Exception:
            with self.db.connect(immediate=True) as conn:  # release the claim
                conn.execute("UPDATE intake_items SET status = 'approved' WHERE id = ?", (item_id,))
            raise
        with self.db.connect(immediate=True) as conn:
            conn.execute("UPDATE intake_items SET task_id = ? WHERE id = ?", (task["id"], item_id))
            _audit(conn, "CONVERT", "INTAKE", item_id, actor, f"Converted to task #{task['id']}",
                   new={"task_id": task["id"]})
        return task

    # ---- reads ----
    @staticmethod
    def _row(conn, item_id: int):
        row = conn.execute("SELECT * FROM intake_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise LookupError(f"intake item #{item_id} not found")
        return row

    def get_item(self, item_id: int) -> dict:
        with self.db.connect() as conn:
            return _public(self._row(conn, item_id))

    def list_items(self, status: str | None = None, limit: int = 500) -> list[dict]:
        if status not in (None, "pending", "approved", "rejected", "converted"):
            raise ValueError("invalid status filter")
        query, params = "SELECT * FROM intake_items", []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY fit_score DESC, id DESC LIMIT ?"
        params.append(max(1, min(int(limit), 5000)))
        with self.db.connect() as conn:
            return [_public(r) for r in conn.execute(query, params)]
