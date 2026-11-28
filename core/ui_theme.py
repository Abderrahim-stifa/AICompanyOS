"""Moroccan-inspired visual identity for the AICompanyOS Streamlit interface."""

import streamlit as st


def apply_custom_theme() -> None:
    """Apply a modern Moroccan palette with restrained zellij geometry."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;500;600;700;800&display=swap');

        :root {
            color-scheme: light;
            --ma-green: #174b43;
            --ma-green-deep: #103a35;
            --ma-teal: #267d78;
            --ma-turquoise: #4baaa0;
            --ma-terracotta: #bd684d;
            --ma-sand: #d9b779;
            --ma-ivory: #f7f3e9;
            --ma-paper: #fffdf8;
            --ma-ink: #263a36;
            --ma-muted: #687873;
            --ma-line: #e4ded0;
        }

        html, body, .stApp, [data-testid="stSidebar"],
        [data-testid="stMarkdownContainer"], .stTextInput, .stTextArea,
        .stSelectbox, .stNumberInput, .stRadio, .stAlert, .stDateInput,
        .stMultiSelect, .stButton, .stDownloadButton, [data-testid="stForm"] {
            font-family: 'Cairo', sans-serif !important;
            direction: rtl;
            text-align: right;
        }

        .stApp {
            background-color: var(--ma-ivory);
            background-image:
                linear-gradient(45deg, rgba(38,125,120,.035) 25%, transparent 25%, transparent 75%, rgba(38,125,120,.035) 75%),
                linear-gradient(-45deg, rgba(189,104,77,.025) 25%, transparent 25%, transparent 75%, rgba(189,104,77,.025) 75%);
            background-size: 34px 34px;
            color: var(--ma-ink);
        }

        [data-testid="stMain"] {
            background: transparent;
        }

        [data-testid="stMainBlockContainer"] {
            position: relative;
            z-index: 1;
            padding-top: 2rem;
            padding-bottom: 2.5rem;
        }

        [data-testid="stSidebar"] {
            background:
                linear-gradient(160deg, rgba(16,58,53,.98), rgba(23,75,67,.98)),
                repeating-linear-gradient(45deg, transparent 0 16px, rgba(217,183,121,.08) 16px 17px);
            border-left: 3px solid var(--ma-sand);
        }
        [data-testid="stSidebar"] * {
            color: #f7f3e9;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
            color: #e8e1d2;
        }
        [data-testid="stSidebar"] [aria-current="page"] {
            background: rgba(75,170,160,.2);
            border-radius: 10px;
            border-right: 3px solid var(--ma-sand);
        }

        h1, h2, h3, h4 {
            color: var(--ma-green-deep) !important;
            letter-spacing: -.25px;
        }
        p, label, [data-testid="stMarkdownContainer"] li {
            color: var(--ma-ink);
        }
        [data-testid="stCaptionContainer"], small {
            color: var(--ma-muted) !important;
        }

        .stButton > button, .stDownloadButton > button,
        [data-testid="stFormSubmitButton"] > button {
            background: linear-gradient(135deg, var(--ma-green), var(--ma-teal));
            color: #fffdf8 !important;
            border: 1px solid rgba(217,183,121,.75);
            border-radius: 11px;
            font-weight: 700;
            min-height: 2.55rem;
            box-shadow: 0 3px 10px rgba(16,58,53,.12);
            transition: transform .18s ease, box-shadow .18s ease, filter .18s ease;
        }
        .stButton > button:hover, .stDownloadButton > button:hover,
        [data-testid="stFormSubmitButton"] > button:hover {
            transform: translateY(-1px);
            filter: brightness(1.07);
            box-shadow: 0 6px 16px rgba(16,58,53,.18);
            border-color: var(--ma-sand);
        }
        .stButton > button:focus, .stDownloadButton > button:focus {
            outline: 2px solid var(--ma-sand);
            outline-offset: 2px;
        }

        [data-testid="stMetric"] {
            background: linear-gradient(145deg, var(--ma-paper), #f0eadc);
            border: 1px solid var(--ma-line);
            border-top: 3px solid var(--ma-teal);
            border-radius: 15px;
            padding: 15px 17px;
            box-shadow: 0 5px 18px rgba(38,58,54,.055);
        }
        [data-testid="stMetricValue"] {
            color: var(--ma-green) !important;
            font-size: 1.9rem !important;
            font-weight: 800 !important;
        }
        [data-testid="stMetricLabel"] {
            color: var(--ma-muted) !important;
            font-weight: 600 !important;
        }
        [data-testid="stMetricDelta"] {
            font-weight: 600;
        }

        .stTextInput > div > div > input,
        .stTextArea > div > div > textarea,
        .stNumberInput input,
        .stDateInput input {
            background-color: var(--ma-paper) !important;
            color: var(--ma-ink) !important;
            border: 1px solid #d7d0c1 !important;
            border-radius: 9px !important;
        }
        .stTextInput > div > div > input:focus,
        .stTextArea > div > div > textarea:focus,
        .stNumberInput input:focus,
        .stDateInput input:focus {
            border-color: var(--ma-teal) !important;
            box-shadow: 0 0 0 2px rgba(38,125,120,.12) !important;
        }
        .stSelectbox [data-baseweb="select"],
        .stMultiSelect [data-baseweb="select"] {
            background-color: var(--ma-paper) !important;
            color: var(--ma-ink) !important;
            border-radius: 9px;
        }

        [data-testid="stHeader"] {
            background: rgba(247,243,233,.92);
            border-bottom: 1px solid rgba(228,222,208,.7);
        }
        [data-testid="stExpander"], [data-testid="stForm"],
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(255,253,248,.82);
            border: 1px solid var(--ma-line);
            border-radius: 13px;
        }
        [data-testid="stDataFrame"], [data-testid="stTable"] {
            border: 1px solid var(--ma-line);
            border-radius: 12px;
            overflow: hidden;
            background: var(--ma-paper);
        }
        [data-testid="stAlert"] {
            border-radius: 11px;
        }
        hr {
            border-color: var(--ma-line);
            margin-top: 1.2rem;
            margin-bottom: 1.2rem;
        }
        a {
            color: var(--ma-teal) !important;
            text-decoration-color: rgba(38,125,120,.45);
        }
        a:hover {
            color: var(--ma-terracotta) !important;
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
