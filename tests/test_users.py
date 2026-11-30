"""User store: hashing, validation, last-admin protection, authentication, audit."""
import json
import sqlite3

import pytest

from core import users as users_mod
from core.users import UserStore, hash_password, verify_password
from core.validator import ValidationError

GOOD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _fast_hashing(monkeypatch):
    monkeypatch.setattr(users_mod, "PBKDF2_ITERATIONS", 1000)


@pytest.fixture
def store(temp_db):
    return UserStore(temp_db)


def test_hash_roundtrip_and_salting():
    first, second = hash_password(GOOD, iterations=1000), hash_password(GOOD, iterations=1000)
    assert first != second  # unique salts
    assert verify_password(GOOD, first)
    assert not verify_password("wrong-password-1", first)


@pytest.mark.parametrize("stored", ["", "garbage", "md5$1$a$b", "pbkdf2_sha256$x$a$b",
                                    "pbkdf2_sha256$1000$!!$!!"])
def test_verify_rejects_malformed_hashes(stored):
    assert verify_password(GOOD, stored) is False


def test_verify_rejects_unbounded_or_wrong_sized_hash_parameters(monkeypatch):
    calls = []
    monkeypatch.setattr(users_mod.hashlib, "pbkdf2_hmac",
                        lambda *args, **kwargs: calls.append(args) or b"x" * 32)
    assert verify_password(GOOD, "pbkdf2_sha256$999999999999$" +
                           "AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 44) is False
    assert verify_password(GOOD, "pbkdf2_sha256$1000$" +
                           "AAAA$" + "A" * 44) is False
    assert calls == []


def test_create_user_stores_hash_not_plaintext(store, temp_db):
    user = store.create_user("alice", GOOD, "manager")
    assert user["role"] == "manager" and user["active"] == 1
    assert "password_hash" not in user
    with temp_db.connect() as conn:
        raw = conn.execute("SELECT password_hash FROM users").fetchone()[0]
    assert GOOD not in raw and raw.startswith("pbkdf2_sha256$")


@pytest.mark.parametrize("username", ["", "ab", "a b", "x" * 51, "bad/name", None])
def test_username_validation(store, username):
    with pytest.raises(ValidationError):
        store.create_user(username, GOOD, "viewer")


def test_arabic_usernames_allowed(store):
    assert store.create_user("عبد_الرحيم", GOOD, "viewer")["username"] == "عبد_الرحيم"


@pytest.mark.parametrize("password", ["short", "", " leading-space-ok-length", None, "x" * 201])
def test_password_validation(store, password):
    with pytest.raises(ValidationError):
        store.create_user("alice", password, "viewer")


def test_invalid_role_rejected(store):
    with pytest.raises(ValidationError):
        store.create_user("alice", GOOD, "root")


def test_duplicate_username_is_case_insensitive(store):
    store.create_user("Alice", GOOD, "viewer")
    with pytest.raises(ValidationError):
        store.create_user("alice", GOOD, "viewer")


def test_authenticate_success_and_failures(store):
    store.create_user("alice", GOOD, "accountant")
    ok = store.authenticate("alice", GOOD)
    assert ok["role"] == "accountant" and "password_hash" not in ok
    assert store.authenticate("ALICE", GOOD) is not None  # username is case-insensitive
    assert store.authenticate("alice", "wrong-password-1") is None
    assert store.authenticate("nobody", GOOD) is None
    assert store.authenticate("", "") is None


def test_authenticate_records_last_login(store):
    user = store.create_user("alice", GOOD, "viewer")
    assert store.get_user(user["id"])["last_login_at"] is None
    store.authenticate("alice", GOOD)
    assert store.get_user(user["id"])["last_login_at"]


def test_inactive_user_cannot_authenticate(store):
    admin = store.create_user("root-admin", GOOD, "admin")
    user = store.create_user("alice", GOOD, "viewer")
    store.set_active(user["id"], False)
    assert store.authenticate("alice", GOOD) is None
    assert store.get_active_by_username("alice") is None
    store.set_active(user["id"], True)
    assert store.authenticate("alice", GOOD) is not None
    assert admin["id"]


def test_cannot_demote_or_disable_last_active_admin(store):
    admin = store.create_user("root-admin", GOOD, "admin")
    with pytest.raises(ValidationError):
        store.set_role(admin["id"], "viewer")
    with pytest.raises(ValidationError):
        store.set_active(admin["id"], False)
    second = store.create_user("second-admin", GOOD, "admin")
    store.set_role(admin["id"], "viewer")  # allowed: another admin remains
    with pytest.raises(ValidationError):
        store.set_active(second["id"], False)


def test_has_active_admin(store):
    assert store.has_active_admin() is False
    store.create_user("alice", GOOD, "viewer")
    assert store.has_active_admin() is False
    store.create_user("boss-user", GOOD, "admin")
    assert store.has_active_admin() is True


def test_change_password(store):
    user = store.create_user("alice", GOOD, "viewer")
    store.change_password(user["id"], "brand-new-password")
    assert store.authenticate("alice", GOOD) is None
    assert store.authenticate("alice", "brand-new-password") is not None
    with pytest.raises(ValidationError):
        store.change_password(user["id"], "short")
    with pytest.raises(LookupError):
        store.change_password(9999, "brand-new-password")


def test_audit_trail_never_contains_secrets(store, temp_db):
    user = store.create_user("alice", GOOD, "viewer", actor="root")
    store.set_role(user["id"], "manager", actor="root")
    store.change_password(user["id"], "brand-new-password", actor="root")
    with temp_db.connect() as conn:
        rows = conn.execute(
            "SELECT action, user_name, details, old_values, new_values "
            "FROM activity_logs WHERE entity_type = 'USER' ORDER BY id"
        ).fetchall()
    assert [r["action"] for r in rows] == ["CREATE", "ROLE_CHANGE", "PASSWORD_CHANGE"]
    assert all(r["user_name"] == "root" for r in rows)
    blob = json.dumps([tuple(r) for r in rows])
    assert "password_hash" not in blob and "pbkdf2" not in blob
    assert GOOD not in blob and "brand-new-password" not in blob


def test_list_users_hides_hashes(store):
    store.create_user("alice", GOOD, "viewer")
    assert all("password_hash" not in u for u in store.list_users())


def test_users_migration_is_reversible(tmp_path):
    from core.database import Database
    from core.migrations import rollback_migration

    db = Database(str(tmp_path / "m.db"))
    db.init()
    with db.connect() as conn:
        assert conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = '0003'"
        ).fetchone()
        newer = sorted(
            (r[0] for r in conn.execute("SELECT version FROM schema_migrations")
             if r[0].isdigit() and r[0] >= "0003"),
            reverse=True,
        )
        assert newer[-1] == "0003"
        for version in newer:  # rollbacks must go newest-first, down to 0003
            rollback_migration(conn, version)
    with db.connect() as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("SELECT * FROM users")
