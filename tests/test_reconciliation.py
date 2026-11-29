"""Bank statement import and reconciliation."""
import pytest

from core.permissions import PermissionDenied, use_role
from core.reconciliation import ReconciliationStore, parse_amount, parse_date, parse_statement
from core.validator import ValidationError

CSV = "date,description,amount,reference\n2026-03-01,Client A,1200.00,REF-1\n2026-03-02,Bank fee,-15.50,\n"


@pytest.fixture
def rec(temp_db):
    return ReconciliationStore(temp_db)


def _paid_invoice(db, price=1000, rate=20, paid_on="2026-03-01", reference="REF-1"):
    task = db.add_task({"title": "Job", "description": "", "source": "direct", "category": "dev",
                        "price": price, "currency": "MAD", "priority": "normal"})
    invoice = db.create_invoice(task["id"], tax_rate=rate)
    db.issue_invoice(invoice["id"])
    db.record_payment(invoice["id"], invoice["amount"], "MAD", paid_on, reference=reference)
    return invoice


@pytest.mark.parametrize("raw,expected", [
    ("1,234.56", "1234.56"), ("1.234,56", "1234.56"), ("1 234,56", "1234.56"),
    ("(100.00)", "-100.00"), ("-5", "-5.00"), ("12,5", "12.50"), ("1,234", "1234.00"),
])
def test_parse_amount(raw, expected):
    assert str(parse_amount(raw)) == expected


@pytest.mark.parametrize("raw", ["", "abc", "1.2.3x", "--5"])
def test_parse_amount_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_parse_date_formats():
    assert parse_date("2026-03-05") == "2026-03-05"
    assert parse_date("05/03/2026") == "2026-03-05"  # day first
    for bad in ("2026-13-01", "31/02/2026", "March 5", ""):
        with pytest.raises(ValueError):
            parse_date(bad)


def test_parse_statement_semicolon_and_debit_credit_columns():
    text = "التاريخ;البيان;مدين;دائن\n01/03/2026;دفعة;;1 500,00\n02/03/2026;رسوم;20,00;\n"
    lines = parse_statement(text, "MAD")
    assert [l["amount"] for l in lines] == [1500.0, -20.0]


def test_parse_statement_reports_all_bad_rows_and_imports_nothing(rec, temp_db):
    bad = "date,amount\n2026-03-01,10\nnope,5\n2026-03-03,xx\n"
    with pytest.raises(ValidationError) as exc:
        rec.import_statement(bad, "MAD")
    assert "السطر 3" in str(exc.value) and "السطر 4" in str(exc.value)
    assert rec.list_lines() == []


@pytest.mark.parametrize("text", ["", "   ", "date,amount\n", "foo,bar\n1,2\n"])
def test_parse_statement_rejects_unusable_files(text):
    with pytest.raises(ValidationError):
        parse_statement(text, "MAD")


def test_import_is_idempotent_but_keeps_genuine_duplicates_within_a_file(rec):
    twin = "date,description,amount\n2026-03-01,Coffee,-5\n2026-03-01,Coffee,-5\n"
    assert rec.import_statement(twin, "MAD")["imported"] == 2  # two real identical lines
    again = rec.import_statement(twin, "MAD")
    assert again["imported"] == 0 and again["skipped_duplicates"] == 2


def test_exact_match_via_reference(rec, temp_db):
    invoice = _paid_invoice(temp_db)
    rec.import_statement(CSV, "MAD")
    line = [l for l in rec.list_lines() if l["amount"] == 1200][0]
    suggestions = rec.suggest_matches(line["id"])
    assert len(suggestions) == 1 and suggestions[0]["reference_match"]
    matched = rec.confirm_match(line["id"], "payment", suggestions[0]["id"], actor="acc")
    assert matched["status"] == "matched" and matched["matched_by"] == "acc"
    assert invoice["amount"] == 1200


def test_amount_must_match_exactly(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement("date,amount\n2026-03-01,1199.99\n", "MAD")
    line = rec.list_lines()[0]
    assert rec.suggest_matches(line["id"]) == []
    with pytest.raises(ValidationError):
        rec.confirm_match(line["id"], "payment", 1)


def test_currency_and_direction_must_match(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement("date,amount\n2026-03-01,1200\n", "USD")  # wrong currency
    rec.import_statement("date,amount\n2026-03-01,-1200\n", "MAD")  # money out vs a payment in
    assert all(rec.suggest_matches(l["id"]) == [] for l in rec.list_lines())


def test_a_payment_cannot_be_matched_twice(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement("date,amount,description\n2026-03-01,1200,a\n2026-03-01,1200,b\n", "MAD")
    first, second = sorted(rec.list_lines(), key=lambda l: l["id"])
    payment_id = rec.suggest_matches(first["id"])[0]["id"]
    rec.confirm_match(first["id"], "payment", payment_id)
    with pytest.raises(ValidationError):
        rec.confirm_match(second["id"], "payment", payment_id)


def test_far_away_dates_are_not_suggested_without_a_reference(rec, temp_db):
    _paid_invoice(temp_db, reference="")
    rec.import_statement("date,amount\n2026-09-01,1200\n", "MAD")
    assert rec.suggest_matches(rec.list_lines()[0]["id"]) == []


def test_auto_match_skips_ambiguous_lines(rec, temp_db):
    _paid_invoice(temp_db, reference="")
    _paid_invoice(temp_db, reference="")  # two identical candidates
    rec.import_statement("date,amount\n2026-03-01,1200\n", "MAD")
    assert rec.auto_match() == {"matched": 0, "still_unmatched": 1}


def test_auto_match_matches_unique_candidates(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement(CSV, "MAD")
    result = rec.auto_match(actor="bot")
    assert result == {"matched": 1, "still_unmatched": 1}  # the fee has no books item


def test_unmatch_frees_the_target(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement(CSV, "MAD")
    rec.auto_match()
    line = [l for l in rec.list_lines() if l["status"] == "matched"][0]
    rec.unmatch(line["id"])
    assert rec.get_line(line["id"])["payment_id"] is None
    assert rec.suggest_matches(line["id"])
    with pytest.raises(ValidationError):
        rec.unmatch(line["id"])


def test_book_line_creates_ledger_entry_and_matches_atomically(rec, temp_db):
    rec.import_statement(CSV, "MAD")
    fee = [l for l in rec.list_lines() if l["amount"] < 0][0]
    booked = rec.book_line(fee["id"], "رسوم بنكية", actor="acc")
    assert booked["status"] == "matched" and booked["ledger_id"]
    with temp_db.connect() as conn:
        row = conn.execute("SELECT kind, amount, currency FROM ledger WHERE id = ?",
                           (booked["ledger_id"],)).fetchone()
    assert (row["kind"], row["amount"], row["currency"]) == ("expense", 15.5, "MAD")
    with pytest.raises(ValidationError):
        rec.book_line(fee["id"], "again")  # no double booking


def test_ignore_and_unignore(rec):
    rec.import_statement(CSV, "MAD")
    line = rec.list_lines()[0]
    assert rec.ignore_line(line["id"], "personal")["status"] == "ignored"
    with pytest.raises(ValidationError):
        rec.ignore_line(line["id"], "again")
    assert rec.unignore_line(line["id"])["status"] == "unmatched"


def test_unknown_ids_and_filters(rec):
    with pytest.raises(LookupError):
        rec.get_line(999)
    with pytest.raises(ValueError):
        rec.list_lines(status="bogus")


def test_summary_and_unreconciled_items(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement(CSV, "MAD")
    rec.auto_match()
    groups = {(g["status"], g["currency"]): g for g in rec.summary()["groups"]}
    assert groups[("matched", "MAD")]["money_in"] == 1200
    assert groups[("unmatched", "MAD")]["money_out"] == 15.5
    # the payment is now matched, so only ledger rows without a bank line remain
    assert all(i["kind"] != "payment" for i in rec.unreconciled_book_items("2026-03-01", "2026-03-31"))
    with pytest.raises(ValueError):
        rec.unreconciled_book_items("2026-03-31", "2026-03-01")


def test_audit_trail_records_import_and_match(rec, temp_db):
    _paid_invoice(temp_db)
    rec.import_statement(CSV, "MAD", actor="acc")
    rec.auto_match(actor="acc")
    with temp_db.connect() as conn:
        actions = [r[0] for r in conn.execute(
            "SELECT action FROM activity_logs WHERE entity_type = 'BANK_LINE' ORDER BY id")]
    assert actions == ["IMPORT", "MATCH"]


def test_writes_require_finance_write_permission(rec):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            rec.import_statement(CSV, "MAD")
    with use_role("manager"):
        with pytest.raises(PermissionDenied):
            rec.import_statement(CSV, "MAD")
    with use_role("accountant"):
        assert rec.import_statement(CSV, "MAD")["imported"] == 2


def test_refund_matches_an_outgoing_line_and_payment_ledger_is_not_a_candidate(rec, temp_db):
    _paid_invoice(temp_db)
    with temp_db.connect() as conn:
        payment_id = conn.execute("SELECT id FROM payments").fetchone()[0]
    temp_db.refund_payment(payment_id, 100, "2026-03-05", reference="RF-1")
    rec.import_statement("date,amount,reference\n2026-03-05,-100,RF-1\n2026-03-01,1200,REF-1\n", "MAD")
    out_line = [l for l in rec.list_lines() if l["amount"] < 0][0]
    in_line = [l for l in rec.list_lines() if l["amount"] > 0][0]
    suggestions = rec.suggest_matches(out_line["id"])
    assert [s["kind"] for s in suggestions] == ["refund"]  # the refund's own expense row is excluded
    assert [s["kind"] for s in rec.suggest_matches(in_line["id"])] == ["payment"]
    assert rec.auto_match()["matched"] == 2
    assert rec.unreconciled_book_items("2026-03-01", "2026-03-31") == []
