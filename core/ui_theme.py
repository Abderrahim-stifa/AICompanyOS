"""Accessible Moroccan zellij visual identity for the AICompanyOS Streamlit UI."""

import streamlit as st


def apply_custom_theme() -> None:
    """Apply a high-contrast ivory, emerald and cobalt zellij-inspired theme."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;500;600;700;800&display=swap');

        :root {
            color-scheme: light;
            --z-ivory: #fbf8ef;
            --z-paper: #fffefa;
            --z-ink: #172c2b;
            --z-muted: #526563;
            --z-emerald: #07584f;
            --z-emerald-deep: #073c38;
            --z-cobalt: #174f91;
            --z-turquoise: #168c89;
            --z-copper: #a94f32;
            --z-gold: #c49a4b;
            --z-line: #d9d2c2;
            --z-focus: #145eae;
        }

        html, body, .stApp, [data-testid="stSidebar"],
        [data-testid="stMarkdownContainer"], .stTextInput, .stTextArea,
        .stSelectbox, .stNumberInput, .stRadio, .stCheckbox, .stAlert,
        .stDateInput, .stMultiSelect, .stButton, .stDownloadButton,
        [data-testid="stForm"], [data-testid="stWidgetLabel"] {
            font-family: 'Cairo', sans-serif !important;
            direction: rtl;
            text-align: right;
        }

        .stApp, [data-testid="stAppViewContainer"] {
            color: var(--z-ink) !important;
            background-color: var(--z-ivory) !important;
            background-image:
                url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='112' height='112' viewBox='0 0 112 112'%3E%3Cpath d='M56 4 68 20 88 12 84 34 106 44 88 56 106 68 84 78 88 100 68 92 56 108 44 92 24 100 28 78 6 68 24 56 6 44 28 34 24 12 44 20Z' fill='none' stroke='%23168c89' stroke-opacity='.10' stroke-width='1.2'/%3E%3Cpath d='M56 25 66 46 87 56 66 66 56 87 46 66 25 56 46 46Z' fill='none' stroke='%23a94f32' stroke-opacity='.08' stroke-width='1.2'/%3E%3Cpath d='M0 0 20 20 M112 0 92 20 M0 112 20 92 M112 112 92 92' stroke='%23c49a4b' stroke-opacity='.10' fill='none'/%3E%3C/svg%3E");
            background-size: 112px 112px;
        }
        [data-testid="stMain"], [data-testid="stMainBlockContainer"] {
            background: transparent !important;
        }
        [data-testid="stMainBlockContainer"] {
            padding-top: 1.8rem;
            padding-bottom: 2.5rem;
            max-width: 1600px;
        }

        /* Sidebar: deep green zellij field with a clear active navigation tile. */
        [data-testid="stSidebar"] {
            background-color: var(--z-emerald-deep) !important;
            background-image:
                linear-gradient(30deg, rgba(22,140,137,.10) 12%, transparent 12.5%, transparent 87%, rgba(22,140,137,.10) 87.5%),
                linear-gradient(150deg, rgba(196,154,75,.08) 12%, transparent 12.5%, transparent 87%, rgba(196,154,75,.08) 87.5%),
                linear-gradient(30deg, rgba(22,140,137,.08) 12%, transparent 12.5%, transparent 87%, rgba(22,140,137,.08) 87.5%);
            background-size: 42px 72px;
            border-left: 4px solid var(--z-gold);
        }
        [data-testid="stSidebar"] *,
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] a {
            color: #fffdf6 !important;
        }
        [data-testid="stSidebar"] [aria-current="page"] {
            background: rgba(255,255,255,.14) !important;
            border-right: 4px solid var(--z-gold);
            border-radius: 8px;
        }
        [data-testid="stSidebar"] button {
            border-color: rgba(255,255,255,.45) !important;
        }

        h1, h2, h3, h4, h5, h6 {
            color: var(--z-emerald-deep) !important;
            font-weight: 800 !important;
        }
        p, li, label, legend, [data-testid="stMarkdownContainer"] {
            color: var(--z-ink);
        }
        [data-testid="stCaptionContainer"], small, .stCaption {
            color: var(--z-muted) !important;
        }
        [data-testid="stWidgetLabel"] p,
        [data-testid="stWidgetLabel"] label,
        .stRadio label, .stCheckbox label {
            color: var(--z-ink) !important;
            font-weight: 600;
        }

        /* Inputs and BaseWeb controls: force readable foreground/background pairs. */
        .stTextInput input, .stTextArea textarea, .stNumberInput input,
        .stDateInput input, [data-baseweb="input"] input,
        [data-baseweb="textarea"] textarea {
            background: var(--z-paper) !important;
            color: var(--z-ink) !important;
            -webkit-text-fill-color: var(--z-ink) !important;
            border: 1px solid #aaa18f !important;
            border-radius: 9px !important;
            caret-color: var(--z-emerald);
        }
        .stTextInput input::placeholder, .stTextArea textarea::placeholder,
        [data-baseweb="input"] input::placeholder,
        [data-baseweb="textarea"] textarea::placeholder {
            color: #657571 !important;
            -webkit-text-fill-color: #657571 !important;
            opacity: 1 !important;
        }
        .stSelectbox [data-baseweb="select"],
        .stMultiSelect [data-baseweb="select"],
        [data-baseweb="select"] > div {
            background: var(--z-paper) !important;
            color: var(--z-ink) !important;
            border-color: #aaa18f !important;
        }
        .stSelectbox [data-baseweb="select"] *,
        .stMultiSelect [data-baseweb="select"] * {
            color: var(--z-ink) !important;
            -webkit-text-fill-color: var(--z-ink) !important;
        }
        [data-baseweb="popover"], [data-baseweb="menu"],
        [data-baseweb="popover"] ul, [data-baseweb="menu"] ul {
            background: var(--z-paper) !important;
            color: var(--z-ink) !important;
        }
        [role="option"], [role="listbox"] li {
            background: var(--z-paper) !important;
            color: var(--z-ink) !important;
        }
        [role="option"]:hover, [role="option"][aria-selected="true"] {
            background: #e4f1ed !important;
            color: var(--z-emerald-deep) !important;
        }
        [data-baseweb="tag"] {
            background: #dceee9 !important;
            color: var(--z-emerald-deep) !important;
        }
        [data-baseweb="tag"] * {
            color: var(--z-emerald-deep) !important;
        }

        /* Buttons, including secondary and form-submit variants. */
        .stButton > button, .stDownloadButton > button,
        [data-testid="stFormSubmitButton"] > button {
            background: linear-gradient(135deg, var(--z-emerald-deep), var(--z-emerald)) !important;
            color: #ffffff !important;
            border: 1px solid var(--z-gold) !important;
            border-radius: 10px !important;
            font-weight: 700 !important;
            min-height: 2.55rem;
            box-shadow: 0 3px 9px rgba(7,60,56,.14);
        }
        .stButton > button *, .stDownloadButton > button *,
        [data-testid="stFormSubmitButton"] > button * {
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff !important;
        }
        .stButton > button:hover, .stDownloadButton > button:hover,
        [data-testid="stFormSubmitButton"] > button:hover {
            background: linear-gradient(135deg, #064b44, #126f67) !important;
            border-color: #8c682b !important;
            filter: brightness(1.06);
        }
        .stButton > button:focus-visible, .stDownloadButton > button:focus-visible,
        [data-testid="stFormSubmitButton"] > button:focus-visible,
        input:focus-visible, textarea:focus-visible {
            outline: 3px solid var(--z-focus) !important;
            outline-offset: 2px !important;
        }
        button:disabled, [aria-disabled="true"] {
            opacity: .72 !important;
        }

        [data-testid="stMetric"] {
            background: var(--z-paper) !important;
            border: 1px solid var(--z-line) !important;
            border-top: 4px solid var(--z-turquoise) !important;
            border-radius: 13px;
            padding: 15px 17px;
            box-shadow: 0 5px 16px rgba(23,44,43,.06);
        }
        [data-testid="stMetricValue"] {
            color: var(--z-emerald-deep) !important;
            font-weight: 800 !important;
        }
        [data-testid="stMetricLabel"], [data-testid="stMetricDelta"] {
            color: var(--z-muted) !important;
        }

        [data-testid="stExpander"], [data-testid="stForm"],
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(255,254,250,.94) !important;
            border: 1px solid var(--z-line) !important;
            border-radius: 12px;
        }
        [data-testid="stDataFrame"], [data-testid="stTable"] {
            background: var(--z-paper);
            border: 1px solid var(--z-line);
            border-radius: 11px;
            overflow: hidden;
        }
        [data-testid="stAlert"] { border-radius: 10px; }
        [data-testid="stHeader"] {
            background: rgba(251,248,239,.96) !important;
            border-bottom: 1px solid var(--z-line);
        }
        hr { border-color: var(--z-line); }
        a { color: var(--z-cobalt) !important; }
        a:hover { color: var(--z-copper) !important; }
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
