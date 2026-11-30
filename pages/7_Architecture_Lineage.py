from __future__ import annotations
"""Page 7: Architecture, Health, Data Lineage & Read-Only SQL Explorer."""

import pandas as pd
import streamlit as st

from etl.db import POSTGRES_VIEWS_SQL
from utils.data_access import (
    execute_readonly_sql,
    get_mongo_summary_and_samples,
    get_table_row_counts,
    load_table,
    render_demo_banner,
)
from utils.ui import apply_custom_theme, render_page_header

apply_custom_theme()
render_page_header(
    title="Architecture & Data Lineage",
    subtitle="System health, ETL pipeline lineage, PostgreSQL/MongoDB stats, and read-only SQL explorer.",
)
health = render_demo_banner()

# /health indicator panel
etl_log = load_table("etl_run_log")
last_etl_time = (
    str(etl_log["finished_at"].iloc[-1]) if not etl_log.empty else "N/A"
)

st.subheader("System Health Indicator")
h1, h2, h3, h4 = st.columns(4)
h1.metric("Postgres", "OK" if health["postgres_ok"] else "FAIL")
h2.metric("MongoDB", "OK" if health["mongo_ok"] else "FAIL")
h3.metric("Last ETL Run", last_etl_time[:19])
h4.metric("Mode", health["mode"].upper())

with st.expander("Connection Diagnostics"):
    st.write(f"- **PostgreSQL**: `{health['postgres_status']}`")
    st.write(f"- **MongoDB ({health['mongo_db']})**: `{health['mongo_status']}`")

st.divider()
st.subheader("Data Lineage & Architecture")
st.graphviz_chart(
    """
    digraph G {
        rankdir=LR;
        node [shape=box, style="rounded,filled", fillcolor="#012237", fontcolor="#ffffff", fontname="Arial", color="#00ed64"];
        edge [color="#00a845"];
        gen [label="Factory Sources\\n(data/generate.py)"];
        mongo [label="MongoDB Atlas\\nsensor_readings\\ninspection_notes", fillcolor="#023430"];
        pg_raw [label="PostgreSQL Tables\\nbatches, inspections,\\nmaintenance_events,\\nmaterial_lots, quality_targets", fillcolor="#012237"];
        etl [label="Python ETL\\n(python -m etl.run)\\nValidate + Quarantine + Features", fillcolor="#001a24"];
        pg_out [label="PostgreSQL Analytics\\nbatch_analysis, quarantine,\\nsensor_gaps, etl_run_log + 6 Views", fillcolor="#012237"];
        app [label="Streamlit Dashboard\\n(Read-Only + Demo Fallback)", fillcolor="#023430"];

        gen -> mongo;
        gen -> pg_raw;
        mongo -> etl;
        pg_raw -> etl;
        etl -> pg_out;
        pg_out -> app;
        mongo -> app;
    }
    """
)

st.divider()
col_pg, col_mg = st.columns(2)

with col_pg:
    st.subheader("PostgreSQL Table Row Counts")
    pg_counts = get_table_row_counts()
    st.dataframe(
        pd.DataFrame([{"table_name": k, "row_count": v} for k, v in pg_counts.items()]),
        use_container_width=True,
        hide_index=True,
    )

with col_mg:
    st.subheader("MongoDB Collection Counts & Sample Docs")
    mg_info = get_mongo_summary_and_samples()
    m1, m2 = st.columns(2)
    m1.metric("sensor_readings", f"{mg_info['sensor_readings_count']:,}")
    m2.metric("inspection_notes", f"{mg_info['inspection_notes_count']:,}")

    with st.expander("Sample sensor_readings document"):
        if mg_info["sensor_samples"]:
            st.json(mg_info["sensor_samples"][0])
        else:
            st.info("No sample documents available.")

    with st.expander("Sample inspection_notes document"):
        if mg_info["note_samples"]:
            st.json(mg_info["note_samples"][0])
        else:
            st.info("No sample documents available.")

st.divider()
st.subheader("Read-Only SQL Explorer (SELECT only, LIMIT 1000)")

PRESET_QUERIES = {
    "Defect Rate by Machine": (
        "SELECT machine_id, COUNT(*) AS n_batches, SUM(units_produced) AS total_units, "
        "SUM(defect_count) AS total_defects, "
        "ROUND(SUM(defect_count) * 1.0 / SUM(units_produced), 4) AS defect_rate "
        "FROM batch_analysis GROUP BY machine_id ORDER BY defect_rate DESC"
    ),
    "Machine x Shift Hotspots": (
        "SELECT machine_id, shift, COUNT(*) AS n_batches, SUM(units_produced) AS total_units, "
        "SUM(defect_count) AS total_defects, "
        "ROUND(SUM(defect_count) * 1.0 / SUM(units_produced), 4) AS defect_rate "
        "FROM batch_analysis GROUP BY machine_id, shift ORDER BY defect_rate DESC"
    ),
    "Top 10 Highest-Defect Batches": (
        "SELECT batch_id, product, machine_id, shift, material_lot, units_produced, "
        "defect_count, ROUND(defect_rate, 4) AS defect_rate, time_since_last_maintenance "
        "FROM batch_analysis ORDER BY defect_rate DESC LIMIT 10"
    ),
    "Quarantine Summary": (
        "SELECT source_table, reason_code, COUNT(*) AS rejected_rows "
        "FROM quarantine GROUP BY source_table, reason_code ORDER BY rejected_rows DESC"
    ),
}

preset_choice = st.selectbox("Preset Queries", list(PRESET_QUERIES.keys()))
sql_input = st.text_area(
    "SQL Query (read-only SELECT)",
    value=PRESET_QUERIES[preset_choice],
    height=110,
)

if st.button("Run Read-Only Query", type="primary"):
    res_df, err = execute_readonly_sql(sql_input)
    col_sql, col_res = st.columns([1, 1.5])
    with col_sql:
        st.markdown("**Executed SQL**")
        st.code(sql_input, language="sql")
    with col_res:
        st.markdown("**Query Result**")
        if err:
            st.error(err)
        else:
            st.dataframe(res_df, use_container_width=True, hide_index=True)

st.divider()
st.subheader("PostgreSQL View Definitions")
for ddl in POSTGRES_VIEWS_SQL:
    st.code(ddl.strip(), language="sql")