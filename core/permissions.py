"""Role-based access control shared by the UI, CLI and service layer.

This module is deliberately free of Streamlit so it can be tested directly.

Enforcement model
-----------------
Web mode: the Streamlit entrypoint registers a *role resolver* that reads the
role from the session. Once a resolver is registered, a missing role means
"deny" (fail closed), which also covers ``st.dialog`` / fragment reruns that
execute outside the main script run.

Library mode (CLI, local JSON API, unit tests): no resolver is registered, the
role comes from a ``ContextVar`` (``use_role`` / ``set_role``) and, when none
is set, the caller is treated as trusted and not restricted.
"""
from __future__ import annotations

import functools
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable

ROLES = ("admin", "manager", "accountant", "viewer")

ROLE_LABELS_AR = {
    "admin": "مدير النظام",
    "manager": "مدير عمليات",
    "accountant": "محاسب",
    "viewer": "مشاهد فقط",
}

# Every permission is "<area>.<read|write>" or a standalone capability.
_READ_ALL = frozenset({
    "dashboard.read", "clients.read", "projects.read", "tasks.read", "agents.read",
})
_FINANCE_AUDIT_READ = frozenset({"finance.read", "logs.read", "audit.read"})

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    # Read-only users do not automatically receive access to financial records
    # or audit snapshots, which may contain personal and commercially sensitive data.
    "viewer": _READ_ALL,
    "accountant": _READ_ALL | _FINANCE_AUDIT_READ | {"finance.write"},
    "manager": _READ_ALL | _FINANCE_AUDIT_READ | {
        "clients.write", "projects.write", "tasks.write", "agents.run", "intake.write",
    },
    "admin": _READ_ALL | _FINANCE_AUDIT_READ | {
        "clients.write", "projects.write", "tasks.write", "agents.run", "intake.write",
        "finance.write", "settings.manage", "users.manage",
    },
}

# Which permission a sidebar page needs in order to be shown at all.
PAGE_PERMISSIONS = {
    "dashboard": "dashboard.read",
    "clients": "clients.read",
    "projects": "projects.read",
    "tasks": "tasks.read",
    "intake": "tasks.read",
    "agents": "agents.read",
    "role_agents": "agents.read",
    "request_planner": "agents.read",
    "deliverables": "agents.read",
    "agent_runs": "agents.read",
    "finance": "finance.read",
    "reconciliation": "finance.read",
    "logs": "logs.read",
    "audit": "audit.read",
    "settings": "settings.manage",
    "users": "users.manage",
}


class PermissionDenied(PermissionError):
    """Raised when the active role lacks a required permission."""


_current_role: ContextVar[str | None] = ContextVar("aicos_current_role", default=None)
_role_resolver: Callable[[], str | None] | None = None


def set_role_resolver(resolver: Callable[[], str | None] | None) -> None:
    """Register (or clear with None) the session-based role lookup for web mode."""
    global _role_resolver
    _role_resolver = resolver


def permissions_for(role: str | None) -> frozenset[str]:
    return ROLE_PERMISSIONS.get(role or "", frozenset())


def has_permission(role: str | None, permission: str) -> bool:
    return permission in permissions_for(role)


def can_view_page(role: str | None, page_key: str) -> bool:
    needed = PAGE_PERMISSIONS.get(page_key)
    return needed is not None and has_permission(role, needed)


def get_role() -> str | None:
    if _role_resolver is not None:
        try:
            role = _role_resolver()
        except Exception:  # no session context available
            role = None
        return role if role in ROLES else None
    return _current_role.get()


def set_role(role: str | None) -> None:
    """Set the role for the current execution context (one Streamlit script run)."""
    if role is not None and role not in ROLES:
        raise ValueError(f"unknown role: {role}")
    _current_role.set(role)


@contextmanager
def use_role(role: str | None):
    token = _current_role.set(role)
    try:
        yield
    finally:
        _current_role.reset(token)


def check(permission: str) -> None:
    """Raise PermissionDenied if a role is active and lacks ``permission``."""
    role = get_role()
    if role is None:
        if _role_resolver is None:
            return  # trusted internal caller (CLI, API, tests)
        raise PermissionDenied("انتهت الجلسة أو تعذر تحديد الصلاحيات. سجّل الدخول من جديد.")
    if not has_permission(role, permission):
        raise PermissionDenied(f"ليس لديك صلاحية تنفيذ هذا الإجراء ({permission}).")


def requires(permission: str):
    """Decorator guarding a service method with ``permission``."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            check(permission)
            return func(*args, **kwargs)
        return wrapper
    return decorator
