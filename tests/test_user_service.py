"""Security regression tests for the v0.6 user, RBAC, and session foundation."""
import pytest

from core.services.user_service import UserService


@pytest.fixture
def users(temp_db, monkeypatch):
    monkeypatch.setenv("AICOS_AUTH_PEPPER", "test-only-pepper-value-with-at-least-32-bytes")
    service = UserService(temp_db)
    admin = service.bootstrap_admin("owner", "a-secure-admin-password")
    return service, admin


def test_bootstrap_creates_only_first_administrator(temp_db, monkeypatch):
    monkeypatch.setenv("AICOS_AUTH_PEPPER", "test-only-pepper-value-with-at-least-32-bytes")
    service = UserService(temp_db)
    first = service.bootstrap_admin("owner", "a-secure-admin-password")
    second = service.bootstrap_admin("another", "another-secure-password")
    assert first["role"] == "administrator"
    assert second is None
    assert len(service.repository.list_users()) == 1


def test_password_is_argon2id_hash_and_never_returned(users):
    service, admin = users
    stored = service.repository.get_user(admin["id"])
    assert stored["password_hash"].startswith("$argon2id$")
    assert "password_hash" not in service.repository.list_users()[0]


def test_role_permissions_are_enforced_in_service(users):
    service, admin = users
    employee = service.create_user(
        "worker", "a-secure-employee-password", "employee", actor_id=admin["id"]
    )
    assert service.has_permission(employee["id"], "tasks.write")
    assert not service.has_permission(employee["id"], "finance.write")
    with pytest.raises(PermissionError):
        service.list_users(employee["id"])
    assert service.list_users(admin["id"])[0]["username"] == "owner"


def test_finance_roles_are_separated_from_project_roles(users):
    service, admin = users
    accountant = service.create_user(
        "bookkeeper", "a-secure-accountant-password", "accountant", actor_id=admin["id"]
    )
    manager = service.create_user(
        "delivery", "a-secure-manager-password", "project_manager", actor_id=admin["id"]
    )
    auditor = service.create_user(
        "reviewer", "a-secure-auditor-password", "auditor", actor_id=admin["id"]
    )
    assert service.has_permission(accountant["id"], "finance.write")
    assert not service.has_permission(accountant["id"], "users.manage")
    assert service.has_permission(manager["id"], "projects.write")
    assert not service.has_permission(manager["id"], "finance.write")
    assert service.has_permission(auditor["id"], "finance.read")
    assert not service.has_permission(auditor["id"], "finance.write")


def test_login_creates_revocable_server_side_session(users):
    service, admin = users
    result = service.authenticate("owner", "a-secure-admin-password", ip_address="192.0.2.10")
    assert result is not None
    assert result["user"]["id"] == admin["id"]
    assert "users.manage" in result["user"]["permissions"]
    assert service.resolve_session(result["token"])["username"] == "owner"
    assert service.revoke_session(result["token"], actor="owner")
    assert service.resolve_session(result["token"]) is None


def test_invalid_passwords_lock_account_after_five_attempts(users):
    service, _ = users
    for _ in range(5):
        assert service.authenticate("owner", "incorrect-password") is None
    assert service.authenticate("owner", "a-secure-admin-password") is None


def test_ip_lockout_applies_across_different_account_names(users):
    service, _ = users
    for index in range(5):
        assert service.authenticate(f"unknown{index}", "incorrect-password",
                                    ip_address="198.51.100.25") is None
    assert service.authenticate("owner", "a-secure-admin-password",
                                ip_address="198.51.100.25") is None


def test_password_change_revokes_all_existing_sessions(users):
    service, admin = users
    session = service.authenticate("owner", "a-secure-admin-password")
    assert service.resolve_session(session["token"])
    assert service.change_password(
        admin["id"], "a-secure-admin-password", "a-new-secure-password"
    )
    assert service.resolve_session(session["token"]) is None
    assert service.authenticate("owner", "a-secure-admin-password") is None
    assert service.authenticate("owner", "a-new-secure-password") is not None


def test_deactivating_user_revokes_sessions_and_blocks_login(users):
    service, admin = users
    worker = service.create_user(
        "worker", "a-secure-employee-password", "employee", actor_id=admin["id"]
    )
    session = service.authenticate("worker", "a-secure-employee-password")
    service.update_user(worker["id"], is_active=False, actor_id=admin["id"])
    assert service.resolve_session(session["token"]) is None
    assert service.authenticate("worker", "a-secure-employee-password") is None


def test_user_cannot_deactivate_own_account(users):
    service, admin = users
    with pytest.raises(ValueError, match="own account"):
        service.update_user(admin["id"], is_active=False, actor_id=admin["id"])


def test_password_policy_and_unknown_roles_are_rejected(users):
    service, admin = users
    with pytest.raises(ValueError, match="12 to 256"):
        service.create_user("short", "too-short", "employee", actor_id=admin["id"])
    with pytest.raises(ValueError, match="unknown role"):
        service.create_user("validname", "a-long-enough-password", "superuser",
                            actor_id=admin["id"])


def test_user_lifecycle_is_written_to_audit_log(users, temp_db):
    service, admin = users
    service.create_user("worker", "a-secure-employee-password", "employee",
                        actor_id=admin["id"])
    events = temp_db.list_system_logs()
    assert any(row["entity_type"] == "USER" and row["action"] == "CREATE"
               for row in events)

def test_last_active_administrator_cannot_be_demoted(users):
    service, admin = users
    with pytest.raises(ValueError, match="last active administrator"):
        service.update_user(admin["id"], role="employee", actor_id=admin["id"])
    assert service.repository.get_user(admin["id"])["role"] == "administrator"


def test_user_service_fails_closed_without_strong_pepper(temp_db, monkeypatch):
    monkeypatch.delenv("AICOS_AUTH_PEPPER", raising=False)
    with pytest.raises(RuntimeError, match="AICOS_AUTH_PEPPER"):
        UserService(temp_db)


def test_user_service_rejects_short_pepper(temp_db, monkeypatch):
    monkeypatch.setenv("AICOS_AUTH_PEPPER", "too-short")
    with pytest.raises(RuntimeError, match="32 random bytes"):
        UserService(temp_db)
