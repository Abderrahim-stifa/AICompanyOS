"""Role-based access control: permission matrix and service-layer enforcement."""
import pytest

from core import permissions
from core.permissions import (
    PermissionDenied, can_view_page, has_permission, use_role,
)
from core.service import Company


@pytest.fixture(autouse=True)
def _clean_state():
    permissions.set_role_resolver(None)
    permissions.set_role(None)
    yield
    permissions.set_role_resolver(None)
    permissions.set_role(None)


@pytest.fixture
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("AICOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AICOS_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("AICOS_LOG_DIR", str(tmp_path / "logs"))
    return Company()


def test_permission_matrix():
    assert has_permission("admin", "users.manage")
    assert not has_permission("manager", "users.manage")
    assert has_permission("manager", "tasks.write")
    assert not has_permission("manager", "finance.write")
    assert has_permission("accountant", "finance.write")
    assert not has_permission("accountant", "tasks.write")
    assert not has_permission("viewer", "finance.read")
    assert not has_permission("viewer", "audit.read")
    assert has_permission("accountant", "finance.read")
    assert not has_permission("viewer", "tasks.write")
    assert not has_permission(None, "dashboard.read")
    assert not has_permission("nonsense", "dashboard.read")


def test_dashboard_financial_summary_requires_finance_permission():
    from core.page_views import can_view_dashboard_finances

    assert can_view_dashboard_finances("admin")
    assert can_view_dashboard_finances("accountant")
    assert can_view_dashboard_finances("manager")
    assert not can_view_dashboard_finances("viewer")
    assert not can_view_dashboard_finances(None)


def test_page_visibility():
    assert can_view_page("admin", "settings")
    assert can_view_page("admin", "users")
    assert not can_view_page("manager", "settings")
    assert not can_view_page("viewer", "users")
    assert not can_view_page("viewer", "finance")
    assert can_view_page("viewer", "dashboard")
    assert not can_view_page("admin", "unknown-page")


def test_direct_page_routes_require_read_permissions():
    from core.page_views import _PAGE_READ_PERMISSIONS

    assert _PAGE_READ_PERMISSIONS["page_finance"] == "finance.read"
    assert _PAGE_READ_PERMISSIONS["show_audit_page"] == "audit.read"
    assert _PAGE_READ_PERMISSIONS["show_users_page"] == "users.manage"
    with use_role("viewer"):
        permissions.check(_PAGE_READ_PERMISSIONS["page_dashboard"])
        with pytest.raises(PermissionDenied):
            permissions.check(_PAGE_READ_PERMISSIONS["page_finance"])
        with pytest.raises(PermissionDenied):
            permissions.check(_PAGE_READ_PERMISSIONS["show_users_page"])
    with use_role("accountant"):
        permissions.check(_PAGE_READ_PERMISSIONS["page_finance"])
        permissions.check(_PAGE_READ_PERMISSIONS["page_tasks"])
        with pytest.raises(PermissionDenied):
            permissions.check("tasks.write")


def test_set_role_rejects_unknown_role():
    with pytest.raises(ValueError):
        permissions.set_role("root")


def test_unrestricted_when_no_role_is_set(company):
    task = company.add_task({"title": "t", "price": 0, "currency": "USD"})
    assert task["id"]


def test_viewer_cannot_write(company):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            company.add_client({"name": "Acme"})
        with pytest.raises(PermissionDenied):
            company.add_task({"title": "t"})
        with pytest.raises(PermissionDenied):
            company.add_ledger({"kind": "income", "amount": 5})


def test_manager_writes_operations_but_not_finance(company):
    with use_role("manager"):
        assert company.add_client({"name": "Acme"})["id"]
        with pytest.raises(PermissionDenied):
            company.add_ledger({"kind": "income", "amount": 5})


def test_accountant_writes_finance_but_not_tasks(company):
    with use_role("accountant"):
        assert company.add_ledger({"kind": "income", "amount": 5})["id"]
        with pytest.raises(PermissionDenied):
            company.add_task({"title": "t"})


def test_direct_database_writes_are_guarded(company):
    with use_role("viewer"):
        with pytest.raises(PermissionDenied):
            company.db.vacuum()
        with pytest.raises(PermissionDenied):
            company.db.add_activity("manager", "x")
    with use_role("manager"):
        with pytest.raises(PermissionDenied):
            company.db.seed_demo()  # settings.manage is admin-only


def test_use_role_restores_previous_role():
    permissions.set_role("manager")
    with use_role("viewer"):
        assert permissions.get_role() == "viewer"
    assert permissions.get_role() == "manager"


def test_web_mode_fails_closed_without_session_role(company):
    permissions.set_role_resolver(lambda: None)
    with pytest.raises(PermissionDenied):
        company.add_client({"name": "Acme"})


def test_web_mode_resolver_wins_over_context(company):
    permissions.set_role_resolver(lambda: "viewer")
    with use_role("admin"):
        with pytest.raises(PermissionDenied):
            company.add_client({"name": "Acme"})


def test_web_mode_resolver_errors_fail_closed(company):
    def boom():
        raise RuntimeError("no script context")
    permissions.set_role_resolver(boom)
    with pytest.raises(PermissionDenied):
        company.add_client({"name": "Acme"})
