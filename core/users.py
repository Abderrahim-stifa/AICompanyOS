"""User accounts: password hashing, storage and last-admin protection.

Streamlit-free. Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes
(``pbkdf2_sha256$iterations$salt$hash``); plaintext is never stored or logged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from datetime import datetime, timezone

from .database import Database, _audit
from .permissions import ROLES, requires
from .validator import ValidationError

MIN_PBKDF2_ITERATIONS = 100_000  # an env override can raise the cost, never lower it below this


def _env_iterations() -> int:
    try:
        value = int(os.environ.get("AICOS_PBKDF2_ITERATIONS", "600000"))
    except ValueError:
        value = 600_000
    return max(value, MIN_PBKDF2_ITERATIONS)


PBKDF2_ITERATIONS = _env_iterations()
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 200
MAX_LOGIN_PASSWORD_LENGTH = 1024  # refuse to hash absurd inputs at login (CPU DoS)
_ALLOWED_SCRIPTS = ("LATIN", "ARABIC")
_USERNAME_RE = re.compile(r"^[\w.\-]{3,50}$")
_ALGORITHM = "pbkdf2_sha256"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str, *, iterations: int | None = None) -> str:
    iterations = iterations or PBKDF2_ITERATIONS
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_ALGORITHM}${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations_raw, salt_b64, hash_b64 = stored.split("$")
        if algorithm != _ALGORITHM:
            return False
        iterations = int(iterations_raw)
        # Stored hashes are database input: cap the work factor to prevent a
        # tampered DB/backup from forcing unbounded CPU during login.
        if not 1 <= iterations <= 2_000_000:
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(hash_b64, validate=True)
        if len(salt) != 16 or len(expected) != 32:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def validate_username(username) -> str:
    if not isinstance(username, str):
        raise ValidationError("اسم المستخدم يجب أن يكون نصاً")
    username = username.strip()
    if not _USERNAME_RE.match(username) or not _is_unambiguous(username):
        raise ValidationError(
            "اسم المستخدم: 3 إلى 50 حرفاً لاتينية أو عربية (دون خلط الأبجديات) "
            "وأرقاماً والرموز . _ - فقط"
        )
    return username


def _is_unambiguous(username: str) -> bool:
    """Reject look-alike names: compatibility forms and mixed/foreign scripts.

    Blocks e.g. fullwidth "ａdmin" or Cyrillic "аdmin" being registered next to
    "admin" to impersonate an administrator. Only one script per name.
    """
    if unicodedata.normalize("NFKC", username) != username:
        return False
    scripts = set()
    for ch in username:
        if ch.isdigit() and not ch.isascii():
            return False
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            script = next((s for s in _ALLOWED_SCRIPTS if name.startswith(s)), None)
            if script is None:
                return False
            scripts.add(script)
    return len(scripts) <= 1


def validate_password(password) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"كلمة المرور يجب ألا تقل عن {MIN_PASSWORD_LENGTH} أحرف"
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError("كلمة المرور طويلة جداً")
    if password.strip() != password:
        raise ValidationError("كلمة المرور لا يجب أن تبدأ أو تنتهي بمسافة")
    return password


def validate_role(role) -> str:
    if role not in ROLES:
        raise ValidationError(f"الدور يجب أن يكون واحداً من: {', '.join(ROLES)}")
    return role


def _public(row) -> dict:
    data = dict(row)
    data.pop("password_hash", None)
    return data


class UserStore:
    def __init__(self, db: Database):
        self.db = db

    # ---- reads ----
    def count_users(self) -> int:
        with self.db.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def list_users(self) -> list[dict]:
        with self.db.connect() as conn:
            return [_public(r) for r in conn.execute("SELECT * FROM users ORDER BY username")]

    def get_user(self, user_id: int) -> dict:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise LookupError(f"user #{user_id} not found")
        return _public(row)

    def get_active_by_username(self, username: str) -> dict | None:
        """Return the public record of an active user, or None."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? AND active = 1",
                (str(username or "").strip(),),
            ).fetchone()
        return _public(row) if row else None

    def has_active_admin(self) -> bool:
        with self.db.connect() as conn:
            return self._active_admin_count(conn) > 0

    # ---- writes ----
    @requires("users.manage")
    def create_user(self, username: str, password: str, role: str,
                    actor: str = "system") -> dict:
        username = validate_username(username)
        validate_password(password)
        validate_role(role)
        password_hash = hash_password(password)
        now = _now()
        with self.db.connect(immediate=True) as conn:
            if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                raise ValidationError("اسم المستخدم مستخدم بالفعل")
            cur = conn.execute(
                """INSERT INTO users (username, password_hash, role, active, created_at, updated_at)
                   VALUES (?, ?, ?, 1, ?, ?)""",
                (username, password_hash, role, now, now),
            )
            row = _public(conn.execute("SELECT * FROM users WHERE id = ?",
                                       (cur.lastrowid,)).fetchone())
            _audit(conn, "CREATE", "USER", row["id"], actor,
                   f"Created user {username} ({role})", new=row)
        return row

    def _active_admin_count(self, conn, excluding: int | None = None) -> int:
        sql = "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
        params: tuple = ()
        if excluding is not None:
            sql += " AND id != ?"
            params = (excluding,)
        return conn.execute(sql, params).fetchone()[0]

    @requires("users.manage")
    def set_role(self, user_id: int, role: str, actor: str = "system") -> dict:
        validate_role(role)
        with self.db.connect(immediate=True) as conn:
            old = self._require(conn, user_id)
            if old["role"] == "admin" and role != "admin" and old["active"] \
                    and self._active_admin_count(conn, excluding=user_id) == 0:
                raise ValidationError("لا يمكن إزالة صلاحية آخر مدير نشط")
            conn.execute("UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
                         (role, _now(), user_id))
            new = self._require(conn, user_id)
            _audit(conn, "ROLE_CHANGE", "USER", user_id, actor,
                   f"{old['username']}: {old['role']} -> {role}",
                   old=_public(old), new=_public(new))
        return _public(new)

    @requires("users.manage")
    def set_active(self, user_id: int, active: bool, actor: str = "system") -> dict:
        with self.db.connect(immediate=True) as conn:
            old = self._require(conn, user_id)
            if not active and old["role"] == "admin" and old["active"] \
                    and self._active_admin_count(conn, excluding=user_id) == 0:
                raise ValidationError("لا يمكن تعطيل آخر مدير نشط")
            conn.execute("UPDATE users SET active = ?, updated_at = ?, "
                         "auth_version = auth_version + 1 WHERE id = ?",
                         (1 if active else 0, _now(), user_id))
            new = self._require(conn, user_id)
            _audit(conn, "ACTIVATE" if active else "DEACTIVATE", "USER", user_id, actor,
                   f"{old['username']} active={bool(active)}",
                   old=_public(old), new=_public(new))
        return _public(new)

    @requires("users.manage")
    def change_password(self, user_id: int, new_password: str, actor: str = "system") -> None:
        validate_password(new_password)
        password_hash = hash_password(new_password)
        with self.db.connect(immediate=True) as conn:
            old = self._require(conn, user_id)
            conn.execute("UPDATE users SET password_hash = ?, updated_at = ?, "
                         "auth_version = auth_version + 1 WHERE id = ?",
                         (password_hash, _now(), user_id))
            _audit(conn, "PASSWORD_CHANGE", "USER", user_id, actor,
                   f"Password changed for {old['username']}")

    def _require(self, conn, user_id: int):
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise LookupError(f"user #{user_id} not found")
        return row

    # ---- authentication ----
    def log_login(self, username: str, success: bool) -> None:
        """Audit a sign-in. Failures are logged only for existing accounts, so
        random usernames cannot be used to flood the audit trail."""
        try:
            with self.db.connect() as conn:
                row = conn.execute("SELECT id, username FROM users WHERE username = ?",
                                   (str(username or "").strip(),)).fetchone()
                if row is None:
                    return
                _audit(conn, "LOGIN" if success else "LOGIN_FAILED", "USER", row["id"],
                       row["username"], f"{'Sign-in' if success else 'Failed sign-in'} "
                       f"for {row['username']}")
        except Exception:  # auditing must never block or break authentication
            pass

    def authenticate(self, username: str, password: str) -> dict | None:
        """Return the public user record on success, else None.

        Unknown users still pay for one hash computation so response time does
        not reveal which usernames exist.
        """
        username = str(username or "").strip()
        password = str(password or "")
        if len(password) > MAX_LOGIN_PASSWORD_LENGTH or len(username) > 200:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
        if row is None:
            hash_password(password or "x", iterations=PBKDF2_ITERATIONS)
            return None
        if not verify_password(password, row["password_hash"]) or not row["active"]:
            return None
        with self.db.connect() as conn:
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?",
                         (_now(), row["id"]))
        return _public(row)
