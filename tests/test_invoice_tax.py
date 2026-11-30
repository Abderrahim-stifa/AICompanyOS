"""Invoice tax breakdown, gapless yearly numbering and the tax summary."""
import json
import re
from datetime import datetime, timezone

import pytest

from core.service import Company
from core.validator import ValidationError, clean_tax_rate
from core.permissions import PermissionDenied, use_role

YEAR = datetime.now(timezone.utc).year


def _task(db, price=1000, currency="MAD"):
    return db.add_task({
        "title": "Job", "description": "", "source": "direct", "category": "dev",
        "price": price, "currency": currency, "priority": "normal",
    })


def _draft(db, price=1000, rate=0.0, currency="MAD"):
    return db.create_invoice(_task(db, price, currency)["id"], tax_rate=rate)


def test_default_is_untaxed_and_backward_compatible(temp_db):
    invoice = temp_db.create_invoice(_task(temp_db)["id"])
    assert invoice["amount"] == 1000
    assert invoice["subtotal"] == 1000
    assert invoice["tax_rate"] == 0 and invoice["tax_amount"] == 0


def test_tax_is_added_on_top_of_the_task_price(temp_db):
    invoice = _draft(temp_db, 1000, 20)
    assert (invoice["subtotal"], invoice["tax_amount"], invoice["amount"]) == (1000, 200, 1200)
    assert invoice["tax_rate"] == 20


def test_tax_rounds_half_up_to_two_decimals(temp_db):
    invoice = _draft(temp_db, 33.33, 20)  # tax 6.666 -> 6.67
    assert invoice["tax_amount"] == 6.67
    assert invoice["amount"] == 40.00
    half = _draft(temp_db, 0.05, 10)  # tax 0.005 -> 0.01 (half-up, not banker's)
    assert half["tax_amount"] == 0.01


@pytest.mark.parametrize("rate", [-1, 100.01, float("nan"), float("inf")])
def test_invalid_rate_is_rejected(temp_db, rate):
    with pytest.raises(ValueError):
        temp_db.create_invoice(_task(temp_db)["id"], tax_rate=rate)


def test_payments_apply_to_the_tax_inclusive_total(temp_db):
    invoice = _draft(temp_db, 1000, 20)
    temp_db.issue_invoice(invoice["id"])
    with pytest.raises(ValueError, match="exceeds remaining"):
        temp_db.record_payment(invoice["id"], 1200.01, "MAD", "2026-01-01")
    temp_db.record_payment(invoice["id"], 1200, "MAD", "2026-01-01")
    paid = [i for i in temp_db.list_invoices() if i["id"] == invoice["id"]][0]
    assert paid["status"] == "paid"


def test_legal_number_is_assigned_only_on_issue(temp_db):
    first, second = _draft(temp_db), _draft(temp_db)
    assert not re.fullmatch(rf"INV-{YEAR}-\d{{6}}", first["invoice_number"])
    issued_first = temp_db.issue_invoice(first["id"])
    issued_second = temp_db.issue_invoice(second["id"])
    assert issued_first["invoice_number"] == f"INV-{YEAR}-000001"
    assert issued_second["invoice_number"] == f"INV-{YEAR}-000002"


def test_numbering_follows_issue_order_not_creation_order(temp_db):
    first, second = _draft(temp_db), _draft(temp_db)
    assert temp_db.issue_invoice(second["id"])["invoice_number"] == f"INV-{YEAR}-000001"
    assert temp_db.issue_invoice(first["id"])["invoice_number"] == f"INV-{YEAR}-000002"


def test_failed_issue_does_not_consume_a_number(temp_db):
    first, second = _draft(temp_db), _draft(temp_db)
    temp_db.issue_invoice(first["id"])
    with pytest.raises(ValueError):
        temp_db.issue_invoice(first["id"])  # already issued
    with pytest.raises(LookupError):
        temp_db.issue_invoice(99999)
    assert temp_db.issue_invoice(second["id"])["invoice_number"] == f"INV-{YEAR}-000002"


def test_voiding_keeps_the_number_and_never_reuses_it(temp_db):
    first = temp_db.issue_invoice(_draft(temp_db)["id"])
    temp_db.void_invoice(first["id"], "mistake")
    voided = [i for i in temp_db.list_invoices() if i["id"] == first["id"]][0]
    assert voided["invoice_number"] == f"INV-{YEAR}-000001"
    assert temp_db.issue_invoice(_draft(temp_db)["id"])["invoice_number"] == f"INV-{YEAR}-000002"


def test_number_change_is_audited(temp_db):
    invoice = _draft(temp_db)
    temp_db.issue_invoice(invoice["id"], user_name="finance")
    event = [e for e in temp_db.list_system_logs() if e["action"] == "ISSUE"][0]
    assert json.loads(event["old_values"])["invoice_number"] != f"INV-{YEAR}-000001"
    assert json.loads(event["new_values"])["invoice_number"] == f"INV-{YEAR}-000001"


def test_tax_summary_excludes_drafts_and_void_and_groups_by_rate(temp_db):
    today = datetime.now(timezone.utc).date().isoformat()
    a = temp_db.issue_invoice(_draft(temp_db, 1000, 20)["id"])
    b = temp_db.issue_invoice(_draft(temp_db, 500, 20)["id"])
    c = temp_db.issue_invoice(_draft(temp_db, 200, 0)["id"])
    voided = temp_db.issue_invoice(_draft(temp_db, 9999, 20)["id"])
    temp_db.void_invoice(voided["id"], "duplicate")
    _draft(temp_db, 7777, 20)  # stays a draft
    summary = temp_db.tax_summary(today, today)
    by_rate = {line["tax_rate"]: line for line in summary["lines"]}
    assert by_rate[20]["invoices"] == 2
    assert (by_rate[20]["net"], by_rate[20]["tax"], by_rate[20]["gross"]) == (1500, 300, 1800)
    assert (by_rate[0]["net"], by_rate[0]["tax"]) == (200, 0)
    assert summary["totals"]["MAD"] == {"net": 1700, "tax": 300, "gross": 2000}
    assert a["id"] and b["id"] and c["id"]


def test_tax_summary_respects_the_date_range_and_currency(temp_db):
    temp_db.issue_invoice(_draft(temp_db, 100, 10, "USD")["id"])
    temp_db.issue_invoice(_draft(temp_db, 100, 10, "MAD")["id"])
    assert temp_db.tax_summary("2000-01-01", "2000-12-31")["lines"] == []
    today = datetime.now(timezone.utc).date().isoformat()
    totals = temp_db.tax_summary(today, today)["totals"]
    assert set(totals) == {"USD", "MAD"}


@pytest.mark.parametrize("start,end", [("nope", "2026-01-01"), ("2026-01-01", "x"),
                                       ("2026-02-01", "2026-01-01")])
def test_tax_summary_validates_dates(temp_db, start, end):
    with pytest.raises(ValueError):
        temp_db.tax_summary(start, end)


@pytest.mark.parametrize("value,ok", [(0, True), ("20", True), (7.5, True), (100, True),
                                      (-0.01, False), (100.01, False), ("abc", False),
                                      (True, False), (None, False), (12.345, False)])
def test_clean_tax_rate(value, ok):
    if ok:
        assert clean_tax_rate(value) == float(value)
    else:
        with pytest.raises(ValidationError):
            clean_tax_rate(value)


@pytest.fixture
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("AICOS_DEFAULT_TAX_RATE", "20")
    return Company()


def test_tax_summary_requires_finance_read_permission(company):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            company.tax_summary("2026-01-01", "2026-12-31")
    with use_role("manager"):
        assert "totals" in company.tax_summary("2026-01-01", "2026-12-31")


def test_service_uses_default_rate_from_settings(company):
    task = company.add_task({"title": "t", "price": 100, "currency": "USD"})
    assert company.create_invoice(task["id"])["amount"] == 120
    assert company.create_invoice(task["id"], tax_rate=0)["amount"] == 100
    with pytest.raises(ValidationError):
        company.create_invoice(task["id"], tax_rate=150)


# ---- printable saved invoice -------------------------------------------------
from core.invoice import generate_saved_invoice_html  # noqa: E402


def test_saved_invoice_html_shows_number_and_tax_lines(temp_db):
    issued = temp_db.issue_invoice(_draft(temp_db, 1000, 20)["id"])
    html = generate_saved_invoice_html(issued, "Acme")
    assert f"INV-{YEAR}-000001" in html
    assert "1,000.00 MAD" in html and "200.00 MAD" in html and "1,200.00 MAD" in html
    assert "(20%)" in html


def test_saved_invoice_html_omits_tax_rows_when_untaxed(temp_db):
    issued = temp_db.issue_invoice(_draft(temp_db, 500, 0)["id"])
    html = generate_saved_invoice_html(issued, "Acme")
    assert "الضريبة (" not in html
    assert "500.00 MAD" in html


def test_saved_invoice_html_handles_legacy_rows_without_subtotal(temp_db):
    issued = dict(temp_db.issue_invoice(_draft(temp_db, 300)["id"]))
    issued["subtotal"] = None  # rows created before the tax migration
    assert "300.00 MAD" in generate_saved_invoice_html(issued, "Acme")


def test_saved_invoice_html_escapes_user_text(temp_db):
    issued = dict(temp_db.issue_invoice(_draft(temp_db, 100)["id"]))
    issued["client_name"] = '<script>alert("x")</script>'
    issued["task_title"] = "<img src=x onerror=alert(1)>"
    html = generate_saved_invoice_html(issued, "<b>Co</b>")
    assert "<script>alert" not in html and "<img src=x" not in html and "<b>Co</b>" not in html
    assert "&lt;script&gt;" in html


def test_saved_invoice_html_rejects_drafts(temp_db):
    with pytest.raises(ValueError, match="issued"):
        generate_saved_invoice_html(_draft(temp_db), "Acme")


# ---- rollback / re-apply safety ---------------------------------------------------
def test_reapplying_the_migration_after_rollback_never_reuses_numbers(tmp_path):
    from core.database import Database
    from core.migrations import rollback_migration

    db = Database(str(tmp_path / "r.db"))
    db.init()
    first = db.issue_invoice(_draft(db)["id"])
    with db.connect() as conn:
        for version in ("0007", "0006", "0005", "0004"):
            rollback_migration(conn, version)
    Database(str(tmp_path / "r.db")).init()  # re-apply everything
    again = Database(str(tmp_path / "r.db"))
    second = again.issue_invoice(_draft(again)["id"])
    assert first["invoice_number"] == f"INV-{YEAR}-000001"
    assert second["invoice_number"] == f"INV-{YEAR}-000002"


def test_issue_skips_a_number_that_is_already_taken(temp_db):
    temp_db.issue_invoice(_draft(temp_db)["id"])
    with temp_db.connect() as conn:  # counter lost, e.g. restored from an older backup
        conn.execute("DELETE FROM invoice_sequences")
    assert temp_db.issue_invoice(_draft(temp_db)["id"])["invoice_number"] == f"INV-{YEAR}-000002"
