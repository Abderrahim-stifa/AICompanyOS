"""Session-based authentication for the Streamlit application.

Configure credentials with AICOS_AUTH_USERNAME and AICOS_AUTH_PASSWORD
environment variables, or Streamlit secrets under [auth].
"""

from __future__ import annotations

import hmac
import os
import sqlite3
import time
import unicodedata
from pathlib import Path

import streamlit as st

from core.database import Database
from core.login_throttle import from_env as _throttle_from_env
from core.permissions import set_role
from core.settings import load_settings
from core.users import UserStore

_AUTHENTICATED_KEY = "aicos_authenticated"
_AUTH_USERNAME_KEY = "aicos_authenticated_username"
_ROLE_KEY = "aicos_role"
_SOURCE_KEY = "aicos_auth_source"  # "db" for user accounts, "shared" for env credentials
_VERSION_KEY = "aicos_auth_version"
_SESSION_CREATED_KEY = "aicos_session_created_at"
_SESSION_LAST_ACTIVITY_KEY = "aicos_session_last_activity"
_DEFAULT_IDLE_TIMEOUT_SECONDS = 30 * 60
_DEFAULT_ABSOLUTE_TIMEOUT_SECONDS = 12 * 60 * 60


def _session_timeout(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return min(max(value, 60), 7 * 24 * 60 * 60)


_SESSION_IDLE_TIMEOUT_SECONDS = _session_timeout(
    "AICOS_SESSION_IDLE_TIMEOUT_SECONDS", _DEFAULT_IDLE_TIMEOUT_SECONDS
)
_SESSION_ABSOLUTE_TIMEOUT_SECONDS = _session_timeout(
    "AICOS_SESSION_ABSOLUTE_TIMEOUT_SECONDS", _DEFAULT_ABSOLUTE_TIMEOUT_SECONDS
)
_THROTTLE = _throttle_from_env()
_SHARED_BUCKET = "shared:env-login"  # failures against the shared env login


class _StoreUnavailable(Exception):
    """The user database exists but cannot be read right now."""


def _throttle_key(username: str) -> str:
    """Normalised bucket key so case/width variants share one counter."""
    return "user:" + unicodedata.normalize("NFKC", str(username or "")).strip().casefold()[:100]


def _db_user_store() -> UserStore | None:
    """Return the user store if the database exists and has the users table.

    Returns None (shared-login mode) only on a genuinely fresh install, so
    authentication never creates or modifies the database by itself. If the
    database exists but cannot be read (locked, corrupt, permissions) this
    raises ``_StoreUnavailable`` and callers fail CLOSED instead of silently
    falling back to the weaker shared login.
    """
    path = load_settings().db_path
    if path != ":memory:" and not Path(path).exists():
        return None
    try:
        store = UserStore(Database(path))
        store.count_users()
        return store
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            return None  # pre-migration database: no accounts yet
        raise _StoreUnavailable(str(exc)) from exc
    except (sqlite3.Error, OSError) as exc:
        raise _StoreUnavailable(str(exc)) from exc


def _clear_session() -> None:
    for key in (_AUTHENTICATED_KEY, _AUTH_USERNAME_KEY, _ROLE_KEY, _SOURCE_KEY,
                _VERSION_KEY, _SESSION_CREATED_KEY, _SESSION_LAST_ACTIVITY_KEY, "username"):
        st.session_state.pop(key, None)
    set_role(None)


def current_role() -> str | None:
    """Role of the authenticated session, or None when not signed in."""
    return st.session_state.get(_ROLE_KEY)


def login_lockout_remaining(username: str = "") -> int:
    """Seconds left before login attempts for ``username`` are accepted again."""
    return max(_THROTTLE.retry_after(_throttle_key(username)),
               _THROTTLE.retry_after(_SHARED_BUCKET))


def _configured_credentials() -> tuple[str, str]:
    """Read credentials from environment variables or Streamlit secrets."""
    username = os.environ.get("AICOS_AUTH_USERNAME", "").strip()
    password = os.environ.get("AICOS_AUTH_PASSWORD", "")

    if username and password:
        return username, password

    try:
        auth_secrets = st.secrets.get("auth", {})
        username = str(auth_secrets.get("username", "")).strip()
        password = str(auth_secrets.get("password", ""))
    except (AttributeError, KeyError, RuntimeError, FileNotFoundError):
        # Streamlit Cloud raises StreamlitSecretNotFoundError (a
        # FileNotFoundError subclass) when no secrets.toml is configured.
        # Treat missing secrets as unconfigured credentials so the login page
        # can render its setup message instead of crashing the whole app.
        return "", ""

    return username, password


def _start_session() -> None:
    now = time.monotonic()
    st.session_state[_SESSION_CREATED_KEY] = now
    st.session_state[_SESSION_LAST_ACTIVITY_KEY] = now


def _session_is_fresh() -> bool:
    """Enforce idle and absolute session lifetimes using the server monotonic clock."""
    created = st.session_state.get(_SESSION_CREATED_KEY)
    last_activity = st.session_state.get(_SESSION_LAST_ACTIVITY_KEY)
    if not isinstance(created, (int, float)) or not isinstance(last_activity, (int, float)):
        return False
    now = time.monotonic()
    if now < created or now < last_activity:
        return False
    if now - last_activity >= _SESSION_IDLE_TIMEOUT_SECONDS:
        return False
    if now - created >= _SESSION_ABSOLUTE_TIMEOUT_SECONDS:
        return False
    st.session_state[_SESSION_LAST_ACTIVITY_KEY] = now
    return True


def is_authenticated() -> bool:
    """Return whether the current session has a valid authenticated identity.

    Account sessions are re-validated against the database on every run, so
    deactivating a user or changing a role takes effect immediately.
    """
    if st.session_state.get(_AUTHENTICATED_KEY) is not True:
        return False
    if not _session_is_fresh():
        _clear_session()
        return False
    username = st.session_state.get(_AUTH_USERNAME_KEY)
    source = st.session_state.get(_SOURCE_KEY, "shared")

    if source == "db":
        try:
            store = _db_user_store()
            user = store.get_active_by_username(username) if store else None
        except (_StoreUnavailable, sqlite3.Error):
            _clear_session()  # fail closed: cannot verify the account right now
            return False
        if user is None or user.get("auth_version", 0) != st.session_state.get(_VERSION_KEY):
            _clear_session()  # deactivated, removed, or password changed elsewhere
            return False
        st.session_state[_ROLE_KEY] = user["role"]
        return True

    configured_username, configured_password = _configured_credentials()
    if not configured_username or not configured_password:
        _clear_session()
        return False
    try:
        store = _db_user_store()
        admin_exists = store is not None and store.has_active_admin()
    except (_StoreUnavailable, sqlite3.Error):
        _clear_session()
        return False
    if admin_exists:
        # The shared login is retired once a real administrator exists.
        _clear_session()
        return False
    if username != configured_username:
        return False
    st.session_state[_ROLE_KEY] = "admin"
    return True


def _login_with_account(store: UserStore, username: str, password: str) -> bool:
    user = store.authenticate(username, password)
    if user is None:
        return False
    st.session_state[_AUTHENTICATED_KEY] = True
    st.session_state[_AUTH_USERNAME_KEY] = user["username"]
    st.session_state[_SOURCE_KEY] = "db"
    st.session_state[_ROLE_KEY] = user["role"]
    st.session_state[_VERSION_KEY] = user.get("auth_version", 0)
    st.session_state["username"] = user["username"]
    _start_session()
    return True


def authenticate(username: str, password: str) -> bool:
    """Validate credentials: user accounts first, then the shared env login.

    The shared login only works while no active administrator account exists,
    so it doubles as the bootstrap and lock-out recovery path.
    """
    username = str(username or "")
    key = _throttle_key(username)
    try:
        store = _db_user_store()
        has_accounts = store is not None and store.count_users() > 0
        admin_exists = has_accounts and store.has_active_admin()
    except (_StoreUnavailable, sqlite3.Error):
        return False  # fail closed: never fall back to the shared login on DB errors

    if has_accounts:
        if _THROTTLE.begin(key):  # reserve a slot BEFORE the slow hash (atomic)
            return False
        ok = _login_with_account(store, username, password)
        _THROTTLE.end(key, success=ok)
        store.log_login(username, ok)
        if ok:
            return True
        if admin_exists:
            return False
        # no active admin yet: the shared bootstrap login is still allowed below

    expected_username, expected_password = _configured_credentials()
    if not expected_username or not expected_password:
        return False

    if _THROTTLE.begin(_SHARED_BUCKET):
        return False
    username_ok = hmac.compare_digest(
        username.strip().encode("utf-8"), expected_username.encode("utf-8"))
    password_ok = hmac.compare_digest(
        str(password or "").encode("utf-8"), expected_password.encode("utf-8"))
    ok = username_ok and password_ok
    _THROTTLE.end(_SHARED_BUCKET, success=ok)
    if ok:
        st.session_state[_AUTHENTICATED_KEY] = True
        st.session_state[_AUTH_USERNAME_KEY] = expected_username
        st.session_state[_SOURCE_KEY] = "shared"
        st.session_state[_ROLE_KEY] = "admin"
        st.session_state["username"] = expected_username
        _start_session()
        return True
    return False


def logout() -> None:
    """Clear authentication state for the current browser session."""
    _clear_session()



def _render_copyright_footer() -> None:
    """Render the author attribution at the bottom of the login screen."""
    st.markdown(
        "<div style='text-align:center; margin:38px auto 18px; padding:14px 8px; "
        "border-top:1px solid #a99f8b; color:#263a32; "
        "font-size:15px; font-weight:600; line-height:1.9'>"
        "AICompanyOS · © 2026 Abderrahim Stifa<br>"
        "All rights reserved.</div>",
        unsafe_allow_html=True,
    )

def show_login() -> bool:
    """Render the login screen and return True only for authenticated sessions."""
    if is_authenticated():
        return True

    st.markdown(
        """
        <div style="max-width:520px;margin:8vh auto 1rem;text-align:center">
          <div style="font-size:2.4rem;font-weight:800">AICompanyOS</div>
          <div style="color:#123f3a;font-size:1.2rem;font-weight:800;line-height:1.8;margin-top:8px">منصة إدارة الأعمال والوكلاء الذكيين</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    configured_username, configured_password = _configured_credentials()
    try:
        store = _db_user_store()
        has_accounts = bool(store and store.count_users() > 0)
    except (_StoreUnavailable, sqlite3.Error):
        st.error("تعذر الوصول إلى قاعدة بيانات المستخدمين. تسجيل الدخول متوقف مؤقتاً.")
        _render_copyright_footer()
        return False
    if not has_accounts and (not configured_username or not configured_password):
        st.error(
            "لم يتم إعداد بيانات الدخول. عيّن AICOS_AUTH_USERNAME و"
            "AICOS_AUTH_PASSWORD في متغيرات البيئة، أو أضفهما إلى "
            "Streamlit secrets داخل القسم [auth]."
        )
        _render_copyright_footer()
        return False

    with st.form("aicos_login"):
        st.subheader("تسجيل الدخول")
        username = st.text_input("اسم المستخدم")
        password = st.text_input("كلمة المرور", type="password")
        submitted = st.form_submit_button("دخول", type="primary", use_container_width=True)

    if submitted:
        if authenticate(username, password):
            st.rerun()
        elif login_lockout_remaining(username):
            st.error("تم إيقاف تسجيل الدخول لهذا الحساب مؤقتاً بسبب محاولات فاشلة متكررة. "
                     "حاول لاحقاً.")
        else:
            st.error("اسم المستخدم أو كلمة المرور غير صحيحة.")

    _render_copyright_footer()
    return False


def check_password() -> bool:
    """Compatibility entry point: show the login form and gate application access."""
    return show_login()
