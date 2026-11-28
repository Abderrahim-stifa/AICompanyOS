"""Regression checks for the shared Streamlit theme's contrast contract."""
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
