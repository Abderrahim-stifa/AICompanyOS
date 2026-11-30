"""Intake queue: normalization, risk screening, human-approval gate, conversion."""
import pytest

from core.intake import IntakeStore, parse_csv, screen_risks
from core.permissions import PermissionDenied, use_role
from core.service import Company
from core.validator import ValidationError


@pytest.fixture
def store(temp_db):
    return IntakeStore(temp_db, "USD")


GOOD = {"title": "ترجمة مقال إلى الإنجليزية", "description": "translate article", "price": "25",
        "currency": "usd", "url": "https://example.com/job/1", "source": "khamsat"}


def test_add_item_classifies_and_scores(store):
    item = store.add_item(GOOD, actor="me")
    assert item["category"] == "translation" and item["status"] == "pending"
    assert item["offered_price"] == 25 and item["currency"] == "USD"
    assert item["risk_flags"] == [] and item["fit_score"] == 100


def test_missing_price_and_unknown_category_lower_score(store):
    item = store.add_item({"title": "something vague"})
    assert item["category"] == "general" and item["offered_price"] is None
    assert item["fit_score"] == 40


@pytest.mark.parametrize("bad", [
    {"title": ""}, {"title": "x", "price": "-1"}, {"title": "x", "price": "abc"},
    {"title": "x", "price": "NaN"}, {"title": "x", "currency": "XXX"},
    {"title": "x", "url": "javascript:alert(1)"}, {"title": "x", "url": "ftp://a.b"}, "nope",
])
def test_invalid_items_are_rejected(store, bad):
    with pytest.raises(ValidationError):
        store.add_item(bad)


def test_duplicates_are_rejected_and_url_identifies_the_job(store):
    store.add_item(GOOD)
    with pytest.raises(ValidationError):
        store.add_item({**GOOD, "title": "different title, same link"})


@pytest.mark.parametrize("text,code", [
    ("do my exam answers for me", "academic_dishonesty"),
    ("write 50 fake review posts", "fake_content"),
    ("need verified account with sms verification", "account_abuse"),
    ("اختراق حساب", "security_abuse"),
    ("send money first then we start", "payment_risk"),
])
def test_risk_screen_flags(text, code):
    assert code in [f["code"] for f in screen_risks(text)]


def test_clean_text_is_not_flagged_by_substrings():
    assert screen_risks("Build a hackathon landing page, bypassing nothing") == []


def test_risky_items_need_explicit_acknowledgement(store):
    item = store.add_item({"title": "write fake review posts", "price": "10"})
    assert item["risk_flags"] and item["fit_score"] == 30  # price only: no category, flagged
    with pytest.raises(ValidationError):
        store.approve(item["id"])
    assert store.approve(item["id"], acknowledge_risks=True, actor="boss")["status"] == "approved"


def test_state_machine(store):
    item = store.add_item(GOOD)
    with pytest.raises(ValidationError):
        store.convert_to_task(item["id"], lambda d, user_name: {"id": 1})  # not approved
    with pytest.raises(ValidationError):
        store.reject(item["id"], "")  # a reason is mandatory
    assert store.reject(item["id"], "too cheap")["status"] == "rejected"
    assert store.approve(item["id"])["status"] == "approved"  # second thoughts are allowed
    with pytest.raises(ValidationError):
        store.approve(item["id"])
    with pytest.raises(LookupError):
        store.approve(9999)


def test_convert_creates_a_task_once(store, tmp_path, monkeypatch):
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "c.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    company = Company()
    s = IntakeStore(company.db)
    item = s.add_item(GOOD)
    s.approve(item["id"])
    task = s.convert_to_task(item["id"], company.add_task_analyzed, actor="boss")
    assert task["title"] == GOOD["title"] and task["price"] == 25 and task["category"] == "translation"
    done = s.get_item(item["id"])
    assert done["status"] == "converted" and done["task_id"] == task["id"]
    with pytest.raises(ValidationError):
        s.convert_to_task(item["id"], company.add_task_analyzed)  # no double conversion


def test_failed_conversion_releases_the_item(store):
    item = store.add_item(GOOD)
    store.approve(item["id"])

    def boom(data, user_name):
        raise RuntimeError("db down")

    with pytest.raises(RuntimeError):
        store.convert_to_task(item["id"], boom)
    assert store.get_item(item["id"])["status"] == "approved"


def test_csv_import_arabic_headers_and_dedupe(store):
    text = "العنوان;السعر;العملة;الرابط\nترجمة ملف;30;MAD;https://a.io/1\nتصميم شعار;;USD;\n"
    assert store.import_csv(text) == {"added": 2, "skipped_duplicates": 0}
    assert store.import_csv(text) == {"added": 0, "skipped_duplicates": 2}
    assert {i["category"] for i in store.list_items()} == {"translation", "design"}


def test_csv_with_any_bad_row_imports_nothing(store):
    with pytest.raises(ValidationError) as exc:
        store.import_csv("title,price\nok job,5\n,5\nbad price,zzz\n")
    assert "السطر 3" in str(exc.value) and "السطر 4" in str(exc.value)
    assert store.list_items() == []


@pytest.mark.parametrize("text", ["", "   ", "title,price\n"])
def test_csv_rejects_empty(text):
    with pytest.raises(ValidationError):
        parse_csv(text)


def test_list_orders_by_fit_and_filters(store):
    store.add_item({"title": "vague thing"})
    best = store.add_item(GOOD)
    assert store.list_items()[0]["id"] == best["id"]
    assert [i["id"] for i in store.list_items("converted")] == []
    with pytest.raises(ValueError):
        store.list_items("bogus")


def test_permissions(store, temp_db):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            store.add_item(GOOD)
    with use_role("accountant"):
        with pytest.raises(PermissionDenied):
            store.import_csv("title\nx\n")
    with use_role("manager"):
        item = store.add_item(GOOD)
        store.approve(item["id"])
        real = temp_db.add_task({"title": "t", "description": "", "source": "x", "category": "dev",
                                 "price": 1, "currency": "USD", "priority": "normal"})
        assert store.convert_to_task(item["id"], lambda d, user_name: real)["id"] == real["id"]


def test_audit_trail(store, temp_db):
    item = store.add_item(GOOD, actor="a")
    store.reject(item["id"], "no", actor="b")
    with temp_db.connect() as conn:
        rows = conn.execute("SELECT action, user_name FROM activity_logs "
                            "WHERE entity_type = 'INTAKE' ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("CREATE", "a"), ("REJECT", "b")]
