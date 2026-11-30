"""Application service for Argon2id identities, RBAC, and revocable sessions."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import re
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from core.repositories.user_repository import UserRepository

_PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2,
                            hash_len=32, salt_len=16, type=Type.ID)
_DUMMY_HASH = _PASSWORDS.hash("not-a-real-user-password")
_USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,49}$")
_ALLOWED_ROLES = {"administrator", "accountant", "project_manager", "employee", "auditor"}


class UserService:
    """Use-cases for user lifecycle and server-side authorization."""

    def __init__(self, database):
        pepper = os.environ.get("AICOS_AUTH_PEPPER", "").encode("utf-8")
        if len(pepper) < 32:
            raise RuntimeError(
                "AICOS_AUTH_PEPPER must be configured with at least 32 random bytes "
                "before enabling user authentication"
            )
        self._pepper = pepper
        self.repository = UserRepository(database)

    @staticmethod
    def _validate_password(password):
        if not isinstance(password, str) or len(password) < 12 or len(password) > 256:
            raise ValueError("password must contain 12 to 256 characters")
        return password

    def _digest(self, value):
        """HMAC identifiers with a deployment secret; never use a source-code default."""
        return hmac.new(
            self._pepper, str(value).encode("utf-8"), hashlib.sha256
        ).hexdigest()

    @staticmethod
    def _verify(password_hash, password):
        try:
            return _PASSWORDS.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def bootstrap_admin(self, username=None, password=None, display_name="مدير النظام"):
        """Create the first administrator only; credentials must be explicitly configured."""
        username = username or os.environ.get("AICOS_BOOTSTRAP_ADMIN_USERNAME", "")
        password = password or os.environ.get("AICOS_BOOTSTRAP_ADMIN_PASSWORD", "")
        if not username or not password:
            return None
        username = username.strip()
        if not _USERNAME.fullmatch(username):
            raise ValueError("username must be 3-50 letters, digits, dots, underscores, or hyphens")
        self._validate_password(password)
        return self.repository.create_first_admin(
            username, display_name.strip()[:100] or username,
            _PASSWORDS.hash(password), "bootstrap",
        )

    def create_user(self, username, password, role, *, display_name=None, actor_id):
        self.require_permission(actor_id, "users.manage")
        username = username.strip() if isinstance(username, str) else ""
        if not _USERNAME.fullmatch(username):
            raise ValueError("username must be 3-50 letters, digits, dots, underscores, or hyphens")
        if role not in _ALLOWED_ROLES:
            raise ValueError("unknown role")
        self._validate_password(password)
        label = (display_name or username).strip()
        if not label or len(label) > 100:
            raise ValueError("display_name must contain 1 to 100 characters")
        return self.repository.create_user(
            username, label, _PASSWORDS.hash(password), role,
            self.repository.get_user(actor_id)["username"],
        )

    def authenticate(self, username, password, *, ip_address=None, user_agent="", session_hours=12):
        username = username.strip() if isinstance(username, str) else ""
        password = password if isinstance(password, str) else ""
        subjects = [("account", self._digest(username.casefold()))] if username else []
        if ip_address:
            subjects.append(("ip", self._digest(ip_address)))
        if self.repository.throttle_locked(subjects):
            return None
        user = self.repository.get_user_by_username(username) if username else None
        candidate_hash = user["password_hash"] if user else _DUMMY_HASH
        valid = self._verify(candidate_hash, password)
        if not user or not user["is_active"] or not valid:
            if subjects:
                self.repository.record_login_failure(subjects)
            return None
        self.repository.clear_login_failures(subjects)
        token = secrets.token_urlsafe(48)
        expires = (datetime.now(timezone.utc) + timedelta(hours=max(1, min(int(session_hours), 24 * 30)))).isoformat(timespec="seconds")
        ip_hash = self._digest(ip_address) if ip_address else None
        identity = self.repository.create_session(
            user["id"], hashlib.sha256(token.encode()).hexdigest(),
            expires, ip_hash, user_agent,
        )
        identity["permissions"] = self.repository.permissions_for_role(identity["role"])
        return {"token": token, "expires_at": expires, "user": identity}

    def resolve_session(self, token):
        if not isinstance(token, str) or len(token) < 32:
            return None
        user = self.repository.get_session_user(hashlib.sha256(token.encode()).hexdigest())
        if user:
            user["permissions"] = self.repository.permissions_for_role(user["role"])
        return user

    def revoke_session(self, token, actor="system"):
        if not isinstance(token, str):
            return False
        return self.repository.revoke_session(
            hashlib.sha256(token.encode()).hexdigest(), actor=actor
        )

    def has_permission(self, user_id, permission):
        user = self.repository.get_user(user_id)
        return bool(user and user["is_active"] and permission in
                    self.repository.permissions_for_role(user["role"]))

    def require_permission(self, user_id, permission):
        if not self.has_permission(user_id, permission):
            raise PermissionError(f"permission required: {permission}")

    def list_users(self, actor_id):
        self.require_permission(actor_id, "users.manage")
        return self.repository.list_users()

    def list_roles(self, actor_id):
        self.require_permission(actor_id, "users.manage")
        return self.repository.list_roles()

    def update_user(self, user_id, *, role=None, is_active=None, actor_id):
        self.require_permission(actor_id, "users.manage")
        if role is not None and role not in _ALLOWED_ROLES:
            raise ValueError("unknown role")
        if user_id == actor_id and is_active is False:
            raise ValueError("you cannot deactivate your own account")
        actor = self.repository.get_user(actor_id)
        return self.repository.update_user(
            user_id, role=role, is_active=is_active, actor=actor["username"]
        )

    def change_password(self, user_id, current_password, new_password):
        user = self.repository.get_user(user_id)
        if not user or not self._verify(user["password_hash"], current_password):
            raise ValueError("current password is incorrect")
        self._validate_password(new_password)
        self.repository.change_password(
            user_id, _PASSWORDS.hash(new_password), user["username"]
        )
        return True
