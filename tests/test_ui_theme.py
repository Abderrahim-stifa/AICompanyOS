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
    assert "--z-ink: #17211e" in css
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


def test_sidebar_widget_labels_keep_light_text_on_dark_surface():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert '[data-testid="stSidebar"] [data-testid="stWidgetLabel"] *' in css
    assert "-webkit-text-fill-color: #fffdf7 !important" in css
    assert ".app-footer" in css


def test_application_navigation_is_grouped_without_dropping_pages():
    from pathlib import Path

    app_source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    expected_groups = (
        "الرئيسية",
        "إدارة الشركة",
        "الذكاء الاصطناعي",
        "المالية والسجلات",
        "النظام",
    )
    expected_pages = (
        "dashboard.py", "clients.py", "projects.py", "tasks.py",
        "agents.py", "role_agents.py", "request_planner.py",
        "deliverables.py", "agent_runs.py", "finance.py",
        "logs.py", "audit.py", "settings.py",
    )
    for group in expected_groups:
        assert f'"{group}"' in app_source
    for page in expected_pages:
        assert app_source.count(f'"pages/{page}"') == 1


def test_logo_uses_the_shared_emerald_and_brass_palette():
    from pathlib import Path

    logo = (Path(__file__).resolve().parents[1] / "assets/aicompanyos-logo.svg").read_text(encoding="utf-8")
    assert "#123f3a" in logo
    assert "#b38a45" in logo
    assert "#ff4d86" not in logo
    assert "#a88bd0" not in logo


def test_page_brand_banner_uses_zellij_mark_not_legacy_pink_robot():
    page_views = (Path(__file__).resolve().parents[1] / "core" / "page_views.py").read_text(
        encoding="utf-8"
    )
    assert 'aria-label="AICompanyOS geometric zellij logo"' in page_views
    assert 'stroke="#b38a45"' in page_views
    assert 'fill="#123f3a"' in page_views
    assert "#ff4d86" not in page_views
    assert "#a88bd0" not in page_views


def test_main_canvas_stays_plain_for_readability_and_zellij_is_confined_to_sidebar():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    main_canvas = css.split("/* Sidebar:", 1)[0]
    sidebar = css.split("/* Sidebar:", 1)[1]
    assert "background-image: none !important" in main_canvas
    assert "background-image: url(" not in main_canvas
    assert "background-image: url(" in sidebar
    assert "stroke-opacity='.20'" in sidebar



def test_dashboard_text_uses_stronger_contrast_and_sidebar_icons_are_explicitly_visible():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert "--z-muted: #34443d" in css
    assert '[data-testid="stSidebar"] [data-testid="stSidebarNav"] svg' in css
    assert "fill: #e8c77e !important" in css
    assert "visibility: visible !important" in css


def test_navigation_preserves_original_familiar_emoji_icons():
    app_source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    expected_icons = (
        "📊", "👥", "📂", "✅", "🤖", "🧠", "🧩", "📦", "🧾", "💰", "📜", "⚙️",
    )
    for icon in expected_icons:
        assert icon in app_source


def test_accessibility_typography_and_high_contrast_palette_are_explicit():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert "--z-ink: #17211e" in css
    assert "--z-muted: #34443d" in css
    assert "font-size: 17px !important" in css
    assert "line-height: 1.65" in css
    assert "min-height: 2.9rem" in css


def test_login_screen_uses_dark_readable_text_on_light_background():
    auth_source = (Path(__file__).resolve().parents[1] / "core" / "auth.py").read_text(encoding="utf-8")
    assert "color:#123f3a" in auth_source
    assert "color:#263a32" in auth_source
    assert "#c4b5fd" not in auth_source
    assert "#94a3b8" not in auth_source



def test_login_form_controls_and_sidebar_emoji_have_explicit_contrast():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert '[data-testid="stFormSubmitButton"] button' in css
    assert 'form button[type="submit"] *' in css
    assert "color: #ffffff !important" in css
    assert '"Noto Color Emoji"' in css
    assert "font-size: 1.2rem !important" in css


def test_agent_dashboard_does_not_render_empty_zero_range_chart():
    page_views = (Path(__file__).resolve().parents[1] / "core" / "page_views.py").read_text(
        encoding="utf-8"
    )
    assert 'int(agent_counts["عدد المهام"].sum()) > 0' in page_views
    assert "لا توجد مهام مسندة إلى الوكلاء بعد" in page_views
    assert '"rangemode": "tozero"' in page_views
    assert '"color": "#17211e"' in page_views


def test_login_subtitle_and_footer_keep_dark_text_on_ivory():
    auth_source = (Path(__file__).resolve().parents[1] / "core" / "auth.py").read_text(
        encoding="utf-8"
    )
    assert 'color:#123f3a;font-size:1.2rem;font-weight:800' in auth_source
    assert 'color:#263a32' in auth_source
    assert 'font-size:15px; font-weight:600' in auth_source


def test_scrollbars_have_visible_contrast_on_main_canvas_and_sidebar():
    with patch("core.ui_theme.st.markdown") as markdown:
        apply_custom_theme()

    css = markdown.call_args.args[0]
    assert "scrollbar-width: auto !important" in css
    assert "scrollbar-color: #245c8f #e8e0d1 !important" in css
    assert "*::-webkit-scrollbar-thumb" in css
    assert "background-color: #245c8f" in css
    assert '[data-testid="stSidebar"] *::-webkit-scrollbar-thumb' in css
    assert "background-color: #f0cf83" in css
    assert "*::-webkit-scrollbar-thumb:hover" in css
    assert "width: 18px" in css
    assert "min-height: 44px" in css
