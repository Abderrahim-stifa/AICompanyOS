"""Regression checks for the shared Streamlit theme's contrast contract."""
from pathlib import Path
from unittest.mock import patch

from core.ui_theme import apply_custom_theme


def test_theme_defines_separate_primary_secondary_and_sidebar_button_contrast():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert "button[data-testid=\"stBaseButton-primary\"]" in css
    assert "button[data-testid=\"stBaseButton-secondary\"]" in css
    assert '[data-testid="stSidebar"] button[kind="primary"]' in css
    assert '[data-testid="stSidebar"] button[kind="secondary"]' in css
    assert "--z-bg: #f7f3e9" in css
    assert "--z-surface: #fffdf8" in css
    assert "--z-ink: #243832" in css
    assert "--z-green-deep: #123f3a" in css


def test_theme_keeps_keyboard_focus_and_reduced_motion_support():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert ":focus-visible" in css
    assert "prefers-reduced-motion: reduce" in css


def test_page_rendering_does_not_reintroduce_legacy_palette_over_shared_theme():
    page_views = (Path(__file__).resolve().parents[1] / "core" / "page_views.py").read_text(
        encoding="utf-8"
    )
    assert "#172033 !important" not in page_views
    assert "#111936" not in page_views
    assert "linear-gradient(110deg,#111b3cdd,#1c2250dd)" not in page_views
    assert "Color, contrast and controls are owned by" in page_views
    assert "background: linear-gradient(110deg, #123f3a, #176b62)" in page_views
