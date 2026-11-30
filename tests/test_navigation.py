"""Simple vs advanced sidebar visibility."""
import pytest

from core.navigation import ADMIN_PAGES, ADVANCED_PAGES, SIMPLE_PAGES, visible_pages
from core.permissions import PAGE_PERMISSIONS, ROLES


def _flat(pages):
    return [key for keys in pages.values() for key in keys]


def test_every_page_belongs_to_exactly_one_group():
    grouped = list(SIMPLE_PAGES) + list(ADVANCED_PAGES) + list(ADMIN_PAGES)
    assert sorted(grouped) == sorted(PAGE_PERMISSIONS)
    assert len(grouped) == len(set(grouped))


def test_default_view_is_short_for_admin():
    pages = _flat(visible_pages("admin", advanced=False))
    assert pages == ["dashboard", "clients", "projects", "tasks", "finance", "users", "settings"]
    assert len(pages) <= 7


def test_advanced_switch_reveals_the_rest():
    simple = set(_flat(visible_pages("admin", advanced=False)))
    advanced = set(_flat(visible_pages("admin", advanced=True)))
    assert simple < advanced and advanced == set(PAGE_PERMISSIONS)


@pytest.mark.parametrize("role", ROLES)
def test_roles_never_see_pages_they_cannot_use(role):
    from core.permissions import can_view_page
    for advanced in (False, True):
        assert all(can_view_page(role, key) for key in _flat(visible_pages(role, advanced)))


def test_viewer_sees_no_finance_or_admin_pages():
    pages = _flat(visible_pages("viewer", advanced=True))
    assert "finance" not in pages and "users" not in pages and "settings" not in pages


def test_unknown_role_sees_nothing():
    assert visible_pages(None, advanced=True) == {}
