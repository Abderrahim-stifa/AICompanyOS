"""Accessible, coordinated Moroccan zellij theme for the Streamlit application."""

import streamlit as st


def apply_custom_theme() -> None:
    """Apply a restrained zellij identity without sacrificing control readability."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;500;600;700;800&display=swap');

        :root {
            color-scheme: light;
            --z-bg: #f7f3e9;
            --z-surface: #fffdf8;
            --z-surface-soft: #eee8da;
            --z-ink: #17211e;
            --z-muted: #34443d; /* high-contrast secondary text for low-vision users */
            --z-green: #176b62;
            --z-green-deep: #123f3a;
            --z-green-hover: #0e554d;
            --z-blue: #245c8f;
            --z-turquoise: #4a9b91;
            --z-terracotta: #a95c43;
            --z-brass: #b38a45;
            --z-border: #d8cfbd;
            --z-focus: #245c8f;
        }

        html, body, .stApp, [data-testid="stSidebar"],
        [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"],
        [data-testid="stForm"], .stButton, .stDownloadButton {
            font-family: 'Cairo', sans-serif !important;
        }
        html, body, .stApp { direction: rtl; font-size: 17px !important; line-height: 1.65 !important; }
        [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"],
        [data-testid="stSidebar"] { text-align: right; }
        .stApp, .stApp p, .stApp li, .stApp label,
        .stApp [data-testid="stWidgetLabel"] *,
        .stApp [data-testid="stMarkdownContainer"] {
            font-size: 1rem;
            line-height: 1.65;
        }
        .stApp h1 { font-size: clamp(1.8rem, 3vw, 2.35rem) !important; }
        .stApp h2 { font-size: clamp(1.45rem, 2.4vw, 1.85rem) !important; }
        .stApp h3 { font-size: 1.25rem !important; }

        /* Main canvas: quiet ivory surface; zellij ornament stays in the brand trim and sidebar. */
        .stApp, [data-testid="stAppViewContainer"] {
            background-color: var(--z-bg) !important;
            color: var(--z-ink) !important;
            background-image: none !important;
        }
        [data-testid="stMain"], [data-testid="stMainBlockContainer"] {
            background: transparent !important;
        }
        [data-testid="stMainBlockContainer"] {
            max-width: 1600px;
            padding-top: 1.6rem;
            padding-bottom: 2.4rem;
        }
        [data-testid="stHeader"] {
            background: rgba(247,243,233,.96) !important;
            border-bottom: 1px solid var(--z-border);
        }

        /* Sidebar: dark green glazed tile field; no dark-on-dark action buttons. */
        [data-testid="stSidebar"] {
            background-color: var(--z-green-deep) !important;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='112' height='112' viewBox='0 0 112 112'%3E%3Cg fill='none' stroke='%23e8c77e' stroke-opacity='.20' stroke-width='1.1' stroke-linejoin='round'%3E%3Cpath d='M28 0 35 21 56 28 35 35 28 56 21 35 0 28 21 21Z M84 56 91 77 112 84 91 91 84 112 77 91 56 84 77 77Z'/%3E%3Cpath d='M28 0 56 28 84 0 M0 28 28 56 0 84 M56 28 84 56 56 84 28 56 M84 56 112 28 M28 56 56 84 28 112'/%3E%3Cpath d='M28 0H56V28H28Z M56 28H84V56H56Z M0 84H28V112H0Z M84 84H112V112H84Z'/%3E%3C/g%3E%3C/svg%3E") !important;
            background-size: 112px 112px !important;
            border-left: 3px solid var(--z-brass);
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] *,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
            color: #fffdf7 !important;
        }
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
            color: #eef5f0 !important;
        }
        [data-testid="stSidebar"] nav a {
            color: #fffdf7 !important;
            border-radius: 7px;
            margin: 2px 0;
        }
        [data-testid="stSidebar"] nav a[aria-current="page"] {
            color: #fffdf7 !important;
            background: rgba(255,255,255,.13) !important;
            border-right: 3px solid var(--z-brass);
        }
        /* Keep Streamlit page icons legible in RTL navigation across emoji fonts. */
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] a {
            display: flex !important;
            align-items: center !important;
            gap: .7rem !important;
            color: #fffdf7 !important;
        }
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] a > span:first-child,
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] a [aria-hidden="true"] {
            color: #f0cf83 !important;
            -webkit-text-fill-color: #f0cf83 !important;
            font-family: "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif !important;
            font-size: 1.2rem !important;
            line-height: 1.2 !important;
            opacity: 1 !important;
            visibility: visible !important;
            min-width: 1.45rem !important;
            text-align: center !important;
        }
        /* Form submit buttons use a different Streamlit test id than ordinary buttons. */
        .stApp [data-testid="stFormSubmitButton"] button,
        .stApp [data-testid="stFormSubmitButton"] button *,
        .stApp form button[type="submit"],
        .stApp form button[type="submit"] * {
            background-color: var(--z-green) !important;
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff !important;
            font-weight: 800 !important;
        }
        .stApp [data-testid="stForm"] [data-testid="stWidgetLabel"],
        .stApp [data-testid="stForm"] [data-testid="stWidgetLabel"] *,
        .stApp [data-testid="stForm"] label,
        .stApp [data-testid="stForm"] label * {
            color: var(--z-ink) !important;
            -webkit-text-fill-color: var(--z-ink) !important;
            font-weight: 700 !important;
        }
        .stApp [data-testid="stForm"] input {
            min-height: 3rem !important;
            border: 1.5px solid #68796f !important;
        }

        /* Navigation icons use explicit brass contrast and stable sizing. */
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] svg,
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] [data-testid="stIconMaterial"],
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] span[aria-hidden="true"] {
            color: #e8c77e !important;
            fill: #e8c77e !important;
            -webkit-text-fill-color: #e8c77e !important;
            opacity: 1 !important;
            visibility: visible !important;
            flex-shrink: 0 !important;
        }
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] svg {
            width: 1.15rem !important;
            height: 1.15rem !important;
        }
        [data-testid="stSidebar"] nav a:hover {
            background: rgba(255,255,255,.09) !important;
        }

        /* Typography: explicit ink colors for headings, body, labels and helper text. */
        .stApp h1, .stApp h2, .stApp h3, .stApp h4,
        .stApp h5, .stApp h6 {
            color: var(--z-green-deep) !important;
            font-weight: 800 !important;
        }
        .stApp [data-testid="stMarkdownContainer"] p,
        .stApp [data-testid="stMarkdownContainer"] li,
        .stApp [data-testid="stWidgetLabel"] *,
        .stApp legend, .stApp .stRadio label, .stApp .stCheckbox label {
            color: var(--z-ink) !important;
        }
        .stApp [data-testid="stCaptionContainer"],
        .stApp [data-testid="stCaptionContainer"] *,
        .stApp small {
            color: var(--z-muted) !important;
        }
        .stApp a { color: var(--z-blue) !important; }
        .stApp a:hover { color: var(--z-terracotta) !important; }

        /* Inputs: light surface + dark text, including placeholders and calendar fields. */
        .stApp input:not([type="checkbox"]):not([type="radio"]),
        .stApp textarea,
        .stApp [data-baseweb="input"] input,
        .stApp [data-baseweb="textarea"] textarea {
            background: var(--z-surface) !important;
            color: var(--z-ink) !important;
            -webkit-text-fill-color: var(--z-ink) !important;
            border-color: #a99f8b !important;
            border-radius: 8px !important;
            caret-color: var(--z-green);
        }
        .stApp input::placeholder, .stApp textarea::placeholder {
            color: #46564e !important;
            -webkit-text-fill-color: #46564e !important;
            opacity: 1 !important;
        }
        .stApp [data-baseweb="select"] > div {
            background: var(--z-surface) !important;
            color: var(--z-ink) !important;
            border-color: #a99f8b !important;
        }
        .stApp [data-baseweb="select"] input,
        .stApp [data-baseweb="select"] span,
        .stApp [data-baseweb="select"] div {
            color: var(--z-ink) !important;
            -webkit-text-fill-color: var(--z-ink) !important;
        }
        [data-baseweb="popover"], [data-baseweb="menu"],
        [data-baseweb="popover"] ul, [data-baseweb="menu"] ul,
        [role="listbox"], [role="option"] {
            background: var(--z-surface) !important;
            color: var(--z-ink) !important;
        }
        [role="option"]:hover, [role="option"][aria-selected="true"] {
            background: #e2eee8 !important;
            color: var(--z-green-deep) !important;
        }
        [data-baseweb="tag"] {
            background: #dcebe4 !important;
            color: var(--z-green-deep) !important;
        }
        [data-baseweb="tag"] * {
            color: var(--z-green-deep) !important;
            -webkit-text-fill-color: var(--z-green-deep) !important;
        }

        /* Buttons: primary and secondary are intentionally different. */
        .stApp button[data-testid="stBaseButton-primary"],
        .stApp button[kind="primary"] {
            background: var(--z-green) !important;
            color: #ffffff !important;
            border: 1px solid var(--z-brass) !important;
            border-radius: 8px !important;
            font-weight: 700 !important;
            min-height: 2.9rem;
            box-shadow: 0 2px 6px rgba(18,63,58,.12);
        }
        .stApp button[data-testid="stBaseButton-primary"] *,
        .stApp button[kind="primary"] * {
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff !important;
        }
        .stApp button[data-testid="stBaseButton-secondary"],
        .stApp button[kind="secondary"] {
            background: var(--z-surface) !important;
            color: var(--z-green-deep) !important;
            border: 1px solid #8b9d91 !important;
            border-radius: 8px !important;
            font-weight: 700 !important;
            min-height: 2.55rem;
        }
        .stApp button[data-testid="stBaseButton-secondary"] *,
        .stApp button[kind="secondary"] * {
            color: var(--z-green-deep) !important;
            -webkit-text-fill-color: var(--z-green-deep) !important;
        }
        .stApp button[data-testid^="stBaseButton-"]:hover,
        .stApp button[kind="primary"]:hover {
            filter: brightness(.94);
        }
        .stApp button[kind="secondary"]:hover {
            background: #e6eee8 !important;
        }

        /* Sidebar actions use the opposite surface from the dark sidebar. */
        [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"],
        [data-testid="stSidebar"] button[kind="primary"] {
            background: var(--z-brass) !important;
            color: #173b35 !important;
            border: 1px solid #e2c78f !important;
        }
        [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] *,
        [data-testid="stSidebar"] button[kind="primary"] * {
            color: #173b35 !important;
            -webkit-text-fill-color: #173b35 !important;
        }
        [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
        [data-testid="stSidebar"] button[kind="secondary"] {
            background: rgba(255,255,255,.08) !important;
            color: #fffdf7 !important;
            border: 1px solid rgba(255,255,255,.62) !important;
        }
        [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] *,
        [data-testid="stSidebar"] button[kind="secondary"] * {
            color: #fffdf7 !important;
            -webkit-text-fill-color: #fffdf7 !important;
        }
        .stApp button:disabled, .stApp [aria-disabled="true"] {
            opacity: .58 !important;
            cursor: not-allowed;
        }
        .stApp button:focus-visible, .stApp input:focus-visible,
        .stApp textarea:focus-visible, .stApp [role="combobox"]:focus-visible {
            outline: 3px solid var(--z-focus) !important;
            outline-offset: 2px !important;
        }

        /* Visible, usable scrollbars: high-contrast blue on ivory and bright brass on zellij.
           Keep native overflow and scrolling behavior intact for mouse, touch and keyboard. */
        html, body, .stApp, [data-testid="stAppViewContainer"],
        [data-testid="stMain"], [data-testid="stSidebar"] {
            scrollbar-width: auto !important;
            scrollbar-color: #245c8f #e8e0d1 !important;
        }
        *::-webkit-scrollbar {
            width: 18px;
            height: 18px;
        }
        *::-webkit-scrollbar-track {
            background: #e8e0d1;
            border-radius: 8px;
        }
        *::-webkit-scrollbar-thumb {
            background-color: #245c8f;
            border: 3px solid #e8e0d1;
            border-radius: 8px;
            min-height: 44px;
        }
        *::-webkit-scrollbar-thumb:hover {
            background-color: #17436c;
        }
        [data-testid="stSidebar"],
        [data-testid="stSidebar"] * {
            scrollbar-color: #f0cf83 #123f3a !important;
        }
        [data-testid="stSidebar"] *::-webkit-scrollbar-track {
            background: #123f3a;
        }
        [data-testid="stSidebar"] *::-webkit-scrollbar-thumb {
            background-color: #f0cf83;
            border: 3px solid #123f3a;
        }
        [data-testid="stSidebar"] *::-webkit-scrollbar-thumb:hover {
            background-color: #fff0bd;
        }

        /* Tabs, expanders, forms, metrics and data surfaces. */
        [data-testid="stTabs"] button {
            color: var(--z-muted) !important;
            border-bottom-color: var(--z-border) !important;
        }
        [data-testid="stTabs"] button[aria-selected="true"] {
            color: var(--z-green-deep) !important;
            border-bottom: 3px solid var(--z-green) !important;
            font-weight: 800 !important;
        }
        [data-testid="stExpander"], [data-testid="stForm"],
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(255,253,248,.96) !important;
            border: 1px solid var(--z-border) !important;
            border-radius: 10px !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary * {
            color: var(--z-green-deep) !important;
        }
        [data-testid="stMetric"] {
            background: var(--z-surface) !important;
            border: 1px solid var(--z-border) !important;
            border-top: 3px solid var(--z-turquoise) !important;
            border-radius: 10px !important;
            padding: 14px 16px;
            box-shadow: 0 3px 10px rgba(36,56,50,.045);
        }
        [data-testid="stMetricValue"] {
            color: var(--z-green-deep) !important;
            font-weight: 800 !important;
        }
        [data-testid="stMetricLabel"], [data-testid="stMetricDelta"] {
            color: var(--z-muted) !important;
        }
        [data-testid="stDataFrame"], [data-testid="stTable"] {
            background: var(--z-surface) !important;
            border: 1px solid var(--z-border);
            border-radius: 9px;
            overflow: hidden;
        }
        [data-testid="stAlert"] { border-radius: 9px !important; }
        hr { border-color: var(--z-border) !important; }


        /* Final sidebar overrides: labels must stay light on the dark rail. */
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"],
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] *,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
            color: #fffdf7 !important;
            -webkit-text-fill-color: #fffdf7 !important;
        }
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
            color: #eef5f0 !important;
            -webkit-text-fill-color: #eef5f0 !important;
        }
        [data-testid="stSidebar"] [data-testid="stImage"] img {
            max-height: 76px;
            width: auto;
            object-fit: contain;
            margin: 0 auto .35rem;
        }
        [data-testid="stSidebar"] [data-testid="stSidebarNav"] {
            padding-top: .35rem;
        }
        [data-testid="stSidebar"] nav a {
            min-height: 2.55rem;
            padding: .45rem .7rem;
            border-radius: 9px;
            font-weight: 600;
        }
        [data-testid="stSidebar"] nav a[aria-current="page"] {
            background: rgba(255,255,255,.16) !important;
            border-right: 3px solid var(--z-brass);
        }
        .app-footer {
            margin-top: 2.5rem;
            padding: 1rem .5rem;
            border-top: 1px solid var(--z-border);
            color: var(--z-muted);
            text-align: center;
            font-size: .8rem;
            line-height: 1.8;
        }

        #MainMenu, footer { visibility: hidden; }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                transition-duration: .01ms !important;
                animation-duration: .01ms !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
