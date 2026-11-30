"""Which pages appear in the sidebar. Streamlit-free so it can be unit tested.

The default ("simple") view shows only the pages needed for day-to-day work.
Everything else is one switch away ("advanced"), so new users are not faced
with sixteen destinations at once.
"""
from __future__ import annotations

from .permissions import can_view_page

# (group title, [page keys]) in display order. Titles are in page_titles below.
SIMPLE_PAGES = ("dashboard", "clients", "projects", "tasks", "finance")
ADMIN_PAGES = ("users", "settings")
ADVANCED_PAGES = (
    "intake", "reconciliation", "agents", "role_agents", "request_planner",
    "deliverables", "agent_runs", "logs", "audit",
)

GROUPS = (
    ("العمل اليومي", SIMPLE_PAGES),
    ("متقدم", ADVANCED_PAGES),
    ("الإدارة", ADMIN_PAGES),
)


def visible_pages(role: str | None, advanced: bool) -> dict[str, list[str]]:
    """Group title -> page keys the role may see, hiding advanced pages by default."""
    result: dict[str, list[str]] = {}
    for title, keys in GROUPS:
        if keys is ADVANCED_PAGES and not advanced:
            continue
        allowed = [key for key in keys if can_view_page(role, key)]
        if allowed:
            result[title] = allowed
    return result
