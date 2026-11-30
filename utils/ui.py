"""Shared UI theme and styling components — MongoDB-inspired dark enterprise theme."""

import streamlit as st

# MongoDB color palette
# Primary BG: #001e2b  Secondary BG: #023430  Accent: #00ed64  Text: #fff  Muted: #889397

CUSTOM_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Euclid+Circular+A:wght@400;500;600;700&family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        background-color: #001e2b;
    }

    /* ── Page header / hero banner ── */
    .page-header {
        background: linear-gradient(135deg, #012e21 0%, #001a24 60%, #001e2b 100%);
        border: 1px solid rgba(0, 237, 100, 0.18);
        border-radius: 12px;
        padding: 28px 32px 22px;
        margin-bottom: 28px;
        position: relative;
        overflow: hidden;
    }
    .page-header::before {
        content: '';
        position: absolute;
        top: -40px; right: -40px;
        width: 200px; height: 200px;
        background: radial-gradient(circle, rgba(0,237,100,0.08) 0%, transparent 70%);
        border-radius: 50%;
    }
    .page-title {
        color: #ffffff;
        font-size: 2rem;
        font-weight: 800;
        margin: 0 0 6px;
        letter-spacing: -0.025em;
        line-height: 1.15;
    }
    .page-subtitle {
        color: #889397;
        font-size: 0.95rem;
        margin: 0;
        line-height: 1.6;
    }
    .page-accent-bar {
        width: 48px; height: 3px;
        background: #00ed64;
        border-radius: 2px;
        margin-bottom: 12px;
    }

    /* ── KPI / metric cards ── */
    .metric-card {
        background: #012237;
        border: 1px solid rgba(0, 237, 100, 0.12);
        border-radius: 10px;
        padding: 20px 24px;
        transition: border-color 0.2s ease, transform 0.2s ease;
    }
    .metric-card:hover {
        border-color: rgba(0, 237, 100, 0.4);
        transform: translateY(-2px);
    }
    .metric-title {
        color: #889397;
        font-size: 0.75rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        margin-bottom: 8px;
    }
    .metric-value {
        color: #ffffff;
        font-size: 1.9rem;
        font-weight: 800;
        line-height: 1.1;
    }
    .metric-delta { font-size: 0.8rem; font-weight: 600; margin-top: 6px; }
    .metric-delta.danger  { color: #f87171; }
    .metric-delta.success { color: #00ed64; }

    /* ── Streamlit native metric boxes ── */
    div[data-testid="stMetric"] {
        background: #012237 !important;
        border: 1px solid rgba(0, 237, 100, 0.14) !important;
        border-radius: 10px !important;
        padding: 16px 20px !important;
    }
    div[data-testid="stMetric"]:hover {
        border-color: rgba(0, 237, 100, 0.45) !important;
    }
    div[data-testid="stMetricLabel"] > div { color: #889397 !important; font-size: 0.75rem !important; text-transform: uppercase; letter-spacing: 0.06em; }
    div[data-testid="stMetricValue"] > div { color: #ffffff !important; font-size: 1.75rem !important; font-weight: 800 !important; }
    div[data-testid="stMetricDelta"] svg { display: none; }

    /* ── Sidebar ── */
    [data-testid="stSidebar"] {
        background-color: #00111a !important;
        border-right: 1px solid rgba(0, 237, 100, 0.08) !important;
    }
    [data-testid="stSidebar"] .stSelectbox label,
    [data-testid="stSidebar"] .stMultiSelect label,
    [data-testid="stSidebar"] .stSlider label,
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 { color: #c4d0d9 !important; }

    /* ── Tabs ── */
    .stTabs [data-baseweb="tab-list"] {
        background-color: #00111a;
        border-radius: 8px;
        padding: 4px;
        gap: 2px;
        border: 1px solid rgba(0, 237, 100, 0.08);
    }
    .stTabs [data-baseweb="tab"] {
        color: #889397;
        border-radius: 6px;
        padding: 8px 18px;
        font-weight: 500;
        font-size: 0.88rem;
    }
    .stTabs [aria-selected="true"] {
        background-color: #023430 !important;
        color: #00ed64 !important;
        font-weight: 700;
    }

    /* ── Charts ── */
    .stPlotlyChart {
        border-radius: 10px;
        overflow: hidden;
        border: 1px solid rgba(0, 237, 100, 0.08);
        background: #012237;
        padding: 6px;
    }

    /* ── Dataframe ── */
    .stDataFrame { border-radius: 10px; overflow: hidden; border: 1px solid rgba(0,237,100,0.08); }

    /* ── Buttons ── */
    .stButton > button {
        background: transparent;
        border: 1px solid #00ed64;
        color: #00ed64;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.88rem;
        padding: 8px 20px;
        transition: background 0.2s, color 0.2s;
    }
    .stButton > button:hover {
        background: #00ed64;
        color: #001e2b;
    }

    /* ── Download buttons ── */
    .stDownloadButton > button {
        background: transparent;
        border: 1px solid rgba(0, 237, 100, 0.5);
        color: #00ed64;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.88rem;
        padding: 8px 20px;
        transition: background 0.2s, color 0.2s;
    }
    .stDownloadButton > button:hover {
        background: #00ed64;
        color: #001e2b;
    }

    /* ── Expander ── */
    .streamlit-expanderHeader {
        background: #012237 !important;
        border: 1px solid rgba(0,237,100,0.1) !important;
        border-radius: 8px !important;
        color: #c4d0d9 !important;
        font-weight: 600 !important;
    }
    .streamlit-expanderContent {
        background: #001a25 !important;
        border: 1px solid rgba(0,237,100,0.08) !important;
        border-top: none !important;
        border-radius: 0 0 8px 8px !important;
    }

    /* ── Info / Warning / Error alerts ── */
    div[data-testid="stAlert"] {
        border-radius: 8px !important;
        border-left: 3px solid #00ed64 !important;
        background: rgba(0, 237, 100, 0.05) !important;
    }

    /* ── Selectbox / Slider ── */
    div[data-baseweb="select"] > div {
        background-color: #012237 !important;
        border-color: rgba(0,237,100,0.2) !important;
        border-radius: 6px !important;
    }
    div[data-baseweb="slider"] div[role="slider"] { background-color: #00ed64 !important; }

    /* ── Code blocks ── */
    code, .stCode { background: #00111a !important; border: 1px solid rgba(0,237,100,0.12) !important; }

    /* ── Divider ── */
    hr { border-color: rgba(0,237,100,0.1) !important; }

    /* ── Subheader accent ── */
    h2, h3 { color: #ffffff !important; }
    h2::after, h3::after { display: none; }

    /* ── Scrollbar ── */
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: #001e2b; }
    ::-webkit-scrollbar-thumb { background: rgba(0,237,100,0.25); border-radius: 3px; }
    ::-webkit-scrollbar-thumb:hover { background: rgba(0,237,100,0.5); }
</style>
"""


def apply_custom_theme():
    """Inject MongoDB-inspired enterprise CSS."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_page_header(title: str, subtitle: str, icon: str = ""):
    """Render a polished MongoDB-style hero header."""
    apply_custom_theme()
    icon_html = f"{icon} " if icon else ""
    st.markdown(
        f"""
        <div class="page-header">
            <div class="page-accent-bar"></div>
            <h1 class="page-title">{icon_html}{title}</h1>
            <p class="page-subtitle">{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
