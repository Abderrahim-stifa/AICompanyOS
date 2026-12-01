"""Tests for the small, local chat command agent."""
import pytest

from core.chat_agent import run_chat_command
from core.permissions import PermissionDenied, use_role
from core.service import Company


@pytest.fixture
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    return Company()


def test_create_task_by_chat(company):
    result = run_chat_command(company, "أنشئ مهمة متابعة العملاء", actor="owner")
    assert result["intent"] == "create_task"
    assert result["row"]["title"] == "متابعة العملاء"
    assert company.db.list_tasks()[0]["id"] == result["row"]["id"]


def test_create_project_by_chat(company):
    result = run_chat_command(company, "أضف مشروع متجر إلكتروني", actor="owner")
    assert result["intent"] == "create_project"
    assert result["row"]["name"] == "متجر إلكتروني"


def test_create_client_by_chat(company):
    result = run_chat_command(company, "سجل عميل شركة النور", actor="owner")
    assert result["intent"] == "create_client"
    assert result["row"]["name"] == "شركة النور"


def test_search_tasks_by_chat(company):
    company.add_task_analyzed({
        "title": "متابعة الحساب",
        "description": "مراجعة الفواتير",
        "source": "test",
        "currency": "MAD",
    })
    result = run_chat_command(company, "اعرض مهام المتابعة")
    assert result["intent"] == "search_tasks"
    assert len(result["rows"]) == 1


def test_show_my_tasks_lists_all_tasks(company):
    company.add_task_analyzed({
        "title": "متابعة الحساب",
        "description": "مراجعة الفواتير",
        "source": "test",
        "currency": "MAD",
    })
    result = run_chat_command(company, "اعرض مهامي")
    assert result["intent"] == "search_tasks"
    assert len(result["rows"]) == 1


def test_execute_request_creates_safe_autopilot_drafts(company):
    result = run_chat_command(company, "نفذ لي برنامج لتسيير مقهى")
    assert result["intent"] == "execute_request"
    assert result["result"]["project"]["id"]
    assert result["result"]["tasks"]


def test_viewer_cannot_create_by_chat(company):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            run_chat_command(company, "أنشئ مهمة متابعة")
