"""Account-based login on top of the shared env login."""
import pytest

from core import auth
from core import users as users_mod
from core.users import UserStore

PASSWORD = "correct-horse-battery"
SHARED = "shared-secret-value"


@pytest.fixture(autouse=True)
def _setup(monkeypatch, temp_db):
    monkeypatch.setattr(users_mod, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth, "_db_user_store", lambda: UserStore(temp_db))
    monkeypatch.setenv("AICOS_AUTH_USERNAME", "operator")
    monkeypatch.setenv("AICOS_AUTH_PASSWORD", SHARED)
    state = {}
    monkeypatch.setattr(auth.st, "session_state", state)
    auth._THROTTLE.reset()
    yield state
    auth._THROTTLE.reset()


@pytest.fixture
def store(temp_db):
    return UserStore(temp_db)


def test_shared_login_works_with_no_accounts(_setup):
    assert auth.authenticate("operator", SHARED) is True
    assert auth.current_role() == "admin"
    assert auth.is_authenticated() is True


def test_account_login_sets_role(store, _setup):
    store.create_user("alice", PASSWORD, "accountant")
    store.create_user("boss-user", PASSWORD, "admin")
    assert auth.authenticate("alice", PASSWORD) is True
    assert auth.current_role() == "accountant"
    assert _setup["username"] == "alice"
    assert auth.is_authenticated() is True


def test_shared_login_is_retired_once_an_admin_exists(store):
    store.create_user("boss-user", PASSWORD, "admin")
    assert auth.authenticate("operator", SHARED) is False


def test_shared_login_still_works_if_only_non_admin_accounts_exist(store):
    store.create_user("alice", PASSWORD, "viewer")
    assert auth.authenticate("operator", SHARED) is True
    assert auth.current_role() == "admin"


def test_existing_shared_session_is_revoked_when_admin_is_created(store):
    assert auth.authenticate("operator", SHARED) is True
    store.create_user("boss-user", PASSWORD, "admin")
    assert auth.is_authenticated() is False
    assert auth.current_role() is None


def test_wrong_password_for_account_fails(store):
    store.create_user("boss-user", PASSWORD, "admin")
    assert auth.authenticate("boss-user", "wrong-password-1") is False
    assert auth.is_authenticated() is False


def test_deactivating_user_revokes_open_session(store):
    store.create_user("boss-user", PASSWORD, "admin")
    alice = store.create_user("alice", PASSWORD, "viewer")
    assert auth.authenticate("alice", PASSWORD) is True
    store.set_active(alice["id"], False)
    assert auth.is_authenticated() is False


def test_role_change_applies_to_open_session(store):
    store.create_user("boss-user", PASSWORD, "admin")
    alice = store.create_user("alice", PASSWORD, "viewer")
    auth.authenticate("alice", PASSWORD)
    assert auth.current_role() == "viewer"
    store.set_role(alice["id"], "manager")
    assert auth.is_authenticated() is True
    assert auth.current_role() == "manager"


def test_failed_account_logins_trigger_lockout(store):
    store.create_user("boss-user", PASSWORD, "admin")
    for _ in range(auth._THROTTLE.max_failures):
        assert auth.authenticate("boss-user", "wrong-password-1") is False
    assert auth.login_lockout_remaining("boss-user") > 0
    assert auth.authenticate("boss-user", PASSWORD) is False


def test_logout_clears_role(store, _setup):
    store.create_user("boss-user", PASSWORD, "admin")
    auth.authenticate("boss-user", PASSWORD)
    auth.logout()
    assert auth.current_role() is None
    assert "username" not in _setup


def test_missing_database_means_shared_mode(monkeypatch, _setup):
    monkeypatch.setattr(auth, "_db_user_store", lambda: None)
    assert auth.authenticate("operator", SHARED) is True
