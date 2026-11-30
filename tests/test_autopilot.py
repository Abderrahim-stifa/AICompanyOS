"""One-box autopilot: a plain request becomes a project, tasks and draft deliverables."""
import pytest

from core import autopilot
from core.autopilot import build_report, describe_result, run_autopilot
from core.permissions import PermissionDenied, use_role
from core.service import Company

CAFE = "أريد برنامج لتسيير مقهى: الطلبات والمخزون والمبيعات اليومية"


@pytest.fixture
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    return Company()


def test_cafe_request_builds_project_tasks_and_a_software_draft(company):
    result = run_autopilot(company, CAFE, actor="owner")
    assert result["understood"] and "هندسة وتطوير البرمجيات" in result["fields"]
    assert result["project"]["name"].startswith("أريد برنامج لتسيير مقهى")
    assert 1 <= len(result["tasks"]) <= 4
    assert all(t["project_id"] == result["project"]["id"] for t in result["tasks"])
    assert all(t["agent"] for t in result["tasks"])
    drafts = result["deliverables"]
    assert drafts and drafts[0]["domain"] == "software"
    assert drafts[0]["status"] == "draft"  # never auto-approved
    meta = drafts[0]["generation_metadata"]
    assert meta["approved"] is False and meta["requires_human_approval"] is True


def test_assigned_tasks_are_persisted_with_their_agent(company):
    result = run_autopilot(company, CAFE)
    stored = {t["id"]: t for t in company.db.list_tasks()}
    for task in result["tasks"]:
        assert stored[task["id"]]["project_id"] == result["project"]["id"]


def test_unrecognised_request_still_gets_a_general_plan(company):
    result = run_autopilot(company, "ساعدني في شيء ما غير واضح تماما")
    assert result["understood"] is False
    assert result["tasks"] and result["deliverables"] == []
    assert "لم أتعرف" in describe_result(result)[0]


def test_too_short_request_creates_nothing(company):
    with pytest.raises(ValueError):
        run_autopilot(company, "قهوة")
    assert company.db.list_projects() == []


def test_overlong_request_is_rejected(company):
    with pytest.raises(ValueError):
        run_autopilot(company, "برنامج " * 400)
    assert company.db.list_projects() == []


@pytest.mark.parametrize("role", ["viewer", "accountant"])
def test_read_only_roles_cannot_run_it(company, role):
    with use_role(role):
        with pytest.raises(PermissionDenied):
            run_autopilot(company, CAFE)
    assert company.db.list_projects() == []


def test_managers_can_run_it(company):
    with use_role("manager"):
        assert run_autopilot(company, CAFE)["project"]["id"]


def test_a_failing_draft_does_not_lose_the_project_and_tasks(company, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(autopilot, "generate_domain_draft", boom)
    result = run_autopilot(company, CAFE)
    assert result["project"]["id"] and result["tasks"]
    assert result["deliverables"] == [] and result["warnings"]


def test_summary_is_plain_language_and_states_the_limits(company):
    lines = describe_result(run_autopilot(company, CAFE))
    text = " ".join(lines)
    assert "فهمت طلبك" in text and "مهام مسندة" in text and "مسودات" in text
    assert "ليست منتجاً نهائياً" in text


def test_report_contains_the_whole_outcome_in_one_document(company):
    result = run_autopilot(company, CAFE)
    report = build_report(result)
    assert report.startswith("# ") and CAFE in report
    assert "هندسة وتطوير البرمجيات" in report
    assert "خطة التنفيذ حسب الوكلاء" in report
    for task in result["tasks"]:
        assert task["agent_name"] in report
    assert "مراجعة بشرية" in report


def test_report_for_an_unrecognised_request_still_has_a_plan(company):
    report = build_report(run_autopilot(company, "ساعدني في شيء ما غير واضح تماما"))
    assert "خطة التنفيذ حسب الوكلاء" in report
