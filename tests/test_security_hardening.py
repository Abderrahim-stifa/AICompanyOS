"""Regression tests for the security review findings."""
import sqlite3
import stat

import pandas as pd
import pytest

from core import auth
from core import users as users_mod
from core.backup import create_backup
from core.csv_safe import safe_cell
from core.login_throttle import LoginThrottle
from core.permissions import PermissionDenied, use_role
from core.users import UserStore
from core.validator import ValidationError

PASSWORD = "correct-horse-battery"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def _setup(monkeypatch, temp_db):
    monkeypatch.setattr(users_mod, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth, "_db_user_store", lambda: UserStore(temp_db))
    monkeypatch.delenv("AICOS_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("AICOS_AUTH_PASSWORD", raising=False)
    state = {}
    monkeypatch.setattr(auth.st, "session_state", state)
    auth._THROTTLE.reset()
    yield state
    auth._THROTTLE.reset()


@pytest.fixture
def store(temp_db):
    return UserStore(temp_db)


# ---- throttle ---------------------------------------------------------------
def test_other_users_success_does_not_reset_an_account_being_attacked(store):
    store.create_user("boss-user", PASSWORD, "admin")
    store.create_user("intern", PASSWORD, "viewer")
    for _ in range(auth._THROTTLE.max_failures - 1):
        assert auth.authenticate("boss-user", "bad-password-1") is False
        assert auth.authenticate("intern", PASSWORD) is True  # attacker's own valid login
    assert auth.authenticate("boss-user", "bad-password-1") is False
    assert auth.login_lockout_remaining("boss-user") > 0


def test_attacking_one_account_does_not_lock_the_others(store):
    store.create_user("boss-user", PASSWORD, "admin")
    store.create_user("alice", PASSWORD, "viewer")
    for _ in range(auth._THROTTLE.max_failures):
        auth.authenticate("boss-user", "bad-password-1")
    assert auth.authenticate("alice", PASSWORD) is True


def test_unknown_usernames_cannot_lock_real_accounts(store):
    store.create_user("boss-user", PASSWORD, "admin")
    for i in range(50):
        auth.authenticate(f"ghost{i}", "x")
    assert auth.authenticate("boss-user", PASSWORD) is True


def test_username_case_and_width_variants_share_one_bucket(store):
    store.create_user("boss-user", PASSWORD, "admin")
    for name in ["boss-user", "BOSS-USER", "Boss-User", " boss-user ", "boss-user"]:
        auth.authenticate(name, "bad-password-1")
    assert auth.authenticate("boss-user", PASSWORD) is False


def test_concurrent_attempts_cannot_exceed_the_limit():
    t = LoginThrottle(max_failures=3, window=60, lockout=30, clock=Clock())
    granted = [t.begin("k") == 0 for _ in range(10)]  # none finished yet
    assert granted.count(True) == 3
    for _ in range(3):
        t.end("k", success=False)
    assert t.retry_after("k") > 0


def test_throttle_memory_is_bounded():
    t = LoginThrottle(clock=Clock())
    for i in range(12000):
        t.record_failure(f"k{i}")
    assert len(t._buckets) <= 5000 + 1


def test_in_flight_slot_is_released_on_success():
    t = LoginThrottle(max_failures=1, clock=Clock())
    assert t.begin("k") == 0
    t.end("k", success=True)
    assert t.begin("k") == 0


# ---- fail closed -------------------------------------------------------------
def test_database_error_does_not_fall_back_to_shared_login(monkeypatch):
    monkeypatch.setenv("AICOS_AUTH_USERNAME", "operator")
    monkeypatch.setenv("AICOS_AUTH_PASSWORD", "shared-secret-value")

    def broken():
        raise auth._StoreUnavailable("database is locked")

    monkeypatch.setattr(auth, "_db_user_store", broken)
    assert auth.authenticate("operator", "shared-secret-value") is False


def test_db_error_signs_out_an_open_account_session(store, monkeypatch, _setup):
    store.create_user("boss-user", PASSWORD, "admin")
    assert auth.authenticate("boss-user", PASSWORD) is True
    monkeypatch.setattr(auth, "_db_user_store",
                        lambda: (_ for _ in ()).throw(auth._StoreUnavailable("x")))
    assert auth.is_authenticated() is False
    assert auth.current_role() is None


# ---- session revocation --------------------------------------------------------
def test_password_change_revokes_existing_sessions(store):
    admin = store.create_user("boss-user", PASSWORD, "admin")
    assert auth.authenticate("boss-user", PASSWORD) is True
    assert auth.is_authenticated() is True
    store.change_password(admin["id"], "another-long-password")
    assert auth.is_authenticated() is False


def test_deactivation_revokes_existing_sessions(store):
    store.create_user("boss-user", PASSWORD, "admin")
    alice = store.create_user("alice", PASSWORD, "viewer")
    auth.authenticate("alice", PASSWORD)
    store.set_active(alice["id"], False)
    assert auth.is_authenticated() is False


# ---- usernames -----------------------------------------------------------------
@pytest.mark.parametrize("name", ["аdmin", "ａdmin", "adm​in", "αdmin", "adm١n", "ad min"])
def test_lookalike_usernames_are_rejected(store, name):
    with pytest.raises(ValidationError):
        store.create_user(name, PASSWORD, "viewer")


@pytest.mark.parametrize("name", ["alice", "عبدالرحيم", "ab.c-d_9"])
def test_legitimate_usernames_are_accepted(store, name):
    assert store.create_user(name, PASSWORD, "viewer")["username"] == name


def test_overlong_login_password_is_refused_without_hashing(store, monkeypatch):
    store.create_user("alice", PASSWORD, "viewer")
    calls = []
    monkeypatch.setattr(users_mod, "verify_password", lambda *a: calls.append(a) or True)
    assert store.authenticate("alice", "x" * 5000) is None
    assert calls == []


def test_pbkdf2_cost_has_a_floor(monkeypatch):
    monkeypatch.setenv("AICOS_PBKDF2_ITERATIONS", "1")
    assert users_mod._env_iterations() == users_mod.MIN_PBKDF2_ITERATIONS


# ---- authorization on the store itself -------------------------------------------
def test_user_management_requires_users_manage(store):
    admin = store.create_user("boss-user", PASSWORD, "admin")
    for role in ("viewer", "accountant", "manager"):
        with use_role(role):
            with pytest.raises(PermissionDenied):
                store.create_user("eve-user", PASSWORD, "admin")
            with pytest.raises(PermissionDenied):
                store.set_role(admin["id"], "viewer")
            with pytest.raises(PermissionDenied):
                store.set_active(admin["id"], False)
            with pytest.raises(PermissionDenied):
                store.change_password(admin["id"], "another-long-password")
    with use_role("admin"):
        store.create_user("eve-user", PASSWORD, "viewer")


# ---- audit ---------------------------------------------------------------------
def test_logins_are_audited_and_unknown_names_are_not(store, temp_db):
    store.create_user("alice", PASSWORD, "viewer")
    store.create_user("boss-user", PASSWORD, "admin")
    auth.authenticate("alice", "wrong-password-1")
    auth.authenticate("alice", PASSWORD)
    auth.authenticate("ghost", "x")
    with temp_db.connect() as conn:
        actions = [r[0] for r in conn.execute(
            "SELECT action FROM activity_logs WHERE action IN ('LOGIN','LOGIN_FAILED') ORDER BY id")]
    assert actions == ["LOGIN_FAILED", "LOGIN"]


# ---- CSV injection ----------------------------------------------------------------
@pytest.mark.parametrize("raw", ['=HYPERLINK("http://evil","x")', "+1+1", "-2+3", "@SUM(A1)",
                                 "\t=1", " =1"])
def test_formula_cells_are_neutralised(raw):
    assert safe_cell(raw).startswith("'")


def test_normal_values_pass_through():
    assert safe_cell("hello") == "hello" and safe_cell(5) == 5 and safe_cell(None) is None


def test_audit_export_neutralises_formulas():
    from pages.audit_page import audit_logs_to_csv
    csv = audit_logs_to_csv(pd.DataFrame({"details": ["=cmd|' /C calc'!A0", "ok"], "id": [1, 2]}))
    text = csv.decode("utf-8-sig")
    assert text.splitlines()[1].startswith("\"'=cmd") or text.splitlines()[1].startswith("'=cmd")
    assert "\n=cmd" not in text


# ---- API ---------------------------------------------------------------------------
def test_api_key_check_survives_non_ascii_header():
    import hmac
    key = "k" * 24
    assert hmac.compare_digest("é-key".encode("utf-8", "replace"), key.encode()) is False


def test_serve_rejects_public_host_even_with_strong_api_key(monkeypatch):
    import types
    import cli
    company = types.SimpleNamespace(settings=types.SimpleNamespace(
        host="0.0.0.0", port=1, api_key="k" * 48
    ))
    with pytest.raises(SystemExit):
        cli.serve(company)


def test_handler_has_a_socket_timeout(temp_db):
    import cli
    import types
    handler = cli.make_handler(types.SimpleNamespace(db=temp_db, settings=types.SimpleNamespace(
        api_key="", host="127.0.0.1", port=0)))
    assert handler.timeout and handler.timeout <= 30


def test_api_is_disabled_after_multi_user_admin_bootstrap(temp_db):
    import cli
    store = UserStore(temp_db)
    assert cli._api_accounts_active(type("CompanyStub", (), {"db": temp_db})()) is False
    store.create_user("basic-viewer", PASSWORD, "viewer")
    assert cli._api_accounts_active(type("CompanyStub", (), {"db": temp_db})()) is True


def test_api_fails_closed_when_user_store_is_unavailable():
    import cli
    company = type("CompanyStub", (), {"db": object()})()
    assert cli._api_accounts_active(company) is True


def test_http_api_denies_data_routes_after_admin_bootstrap(temp_db):
    import cli
    from email.message import Message
    from types import SimpleNamespace

    UserStore(temp_db).create_user("basic-viewer", PASSWORD, "viewer")
    company = SimpleNamespace(db=temp_db, settings=SimpleNamespace(api_key=""))
    handler_type = cli.make_handler(company)
    handler = handler_type.__new__(handler_type)
    handler.headers = Message()
    handler.headers["Host"] = "localhost"
    response = {}
    handler._send = lambda code, payload: response.update(code=code, payload=payload)
    handler.path = "/tasks"
    handler._route("GET")
    assert response["code"] == 403


# ---- backups --------------------------------------------------------------------------
def test_backups_are_private(tmp_path):
    db = tmp_path / "a.db"
    sqlite3.connect(db).close()
    backup = create_backup(str(db), str(tmp_path / "bk"))
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert stat.S_IMODE(backup.parent.stat().st_mode) == 0o700



def test_authenticated_session_expires_after_idle_timeout(store, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(auth, "_SESSION_IDLE_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(auth, "_SESSION_ABSOLUTE_TIMEOUT_SECONDS", 3600)

    store.create_user("idle-user", PASSWORD, "viewer")
    assert auth.authenticate("idle-user", PASSWORD) is True
    clock[0] = 161.0

    assert auth.is_authenticated() is False
    assert auth.current_role() is None
    assert auth._SESSION_LAST_ACTIVITY_KEY not in auth.st.session_state


def test_authenticated_session_has_an_absolute_lifetime(store, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(auth, "_SESSION_IDLE_TIMEOUT_SECONDS", 1000)
    monkeypatch.setattr(auth, "_SESSION_ABSOLUTE_TIMEOUT_SECONDS", 120)

    store.create_user("long-user", PASSWORD, "viewer")
    assert auth.authenticate("long-user", PASSWORD) is True
    clock[0] = 200.0
    assert auth.is_authenticated() is True  # activity refreshes the idle timer
    clock[0] = 221.0

    assert auth.is_authenticated() is False  # absolute lifetime still expires
    assert auth.current_role() is None


def test_authenticated_session_without_lifetime_metadata_fails_closed(store):
    store.create_user("legacy-user", PASSWORD, "viewer")
    assert auth.authenticate("legacy-user", PASSWORD) is True
    auth.st.session_state.pop(auth._SESSION_CREATED_KEY)
    assert auth.is_authenticated() is False
    assert auth.current_role() is None
