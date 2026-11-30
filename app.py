"""Main entrypoint for the Manufacturing Defect Root-Cause Dashboard (Read-Only)."""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="Manufacturing Defect Root-Cause Dashboard",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

pages = [
    st.Page("pages/1_Overview.py", title="1. Overview", icon="📊", default=True),
    st.Page("pages/2_Data_Quality.py", title="2. Data Quality", icon="🛡️"),
    st.Page("pages/3_Defect_Rates.py", title="3. Defect Rates", icon="📈"),
    st.Page("pages/4_Hotspots.py", title="4. Hotspots", icon="🔥"),
    st.Page("pages/5_Sensors_Maintenance.py", title="5. Sensors & Maintenance", icon="🔧"),
    st.Page("pages/6_Ranked_Associations.py", title="6. Ranked Associations", icon="🔬"),
    st.Page("pages/7_Architecture_Lineage.py", title="7. Architecture & Lineage", icon="🏛️"),
    st.Page("pages/8_Report.py", title="8. Report", icon="📄"),
]

st.sidebar.title("🏭 Defect Analytics")
st.sidebar.caption("Read-only quality analytics platform")

pg = st.navigation(pages)
pg.run()
