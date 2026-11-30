from __future__ import annotations
"""Page 2: Data Quality - validation summary, quarantine rows, sensor gaps, ETL log."""

import plotly.express as px
import streamlit as st

from utils.data_access import load_table, render_demo_banner
from utils.ui import apply_custom_theme, render_page_header

apply_custom_theme()
render_page_header(
    title="Data Quality",
    subtitle="Validation results, quarantined records, sensor gap analysis, and ETL run history.",
)
render_demo_banner()

val_sum = load_table("validation_summary")
quarantine = load_table("quarantine")
sensor_gaps = load_table("sensor_gaps")
etl_log = load_table("etl_run_log")

st.subheader("Validation Summary per Check")
if val_sum.empty:
    st.info("No validation summary records found.")
else:
    st.dataframe(val_sum, use_container_width=True, hide_index=True)

st.divider()
col1, col2 = st.columns([1, 2])

with col1:
    st.subheader("Quarantine Breakdown")
    if quarantine.empty:
        st.success("Zero quarantined rows.")
    else:
        q_counts = (
            quarantine.groupby("reason_code", as_index=False)
            .agg(rejected_rows=("record_id", "count"))
            .sort_values("rejected_rows", ascending=False)
        )
        fig_q = px.bar(
            q_counts,
            x="rejected_rows",
            y="reason_code",
            orientation="h",
            title="Rejected Rows by Reason Code",
            color="reason_code",
            color_discrete_sequence=["#00ed64", "#00a845", "#007a30", "#005520", "#003310"],
        )
        fig_q.update_layout(
            showlegend=False,
            height=320,
            template="plotly_dark",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,20,30,0.5)",
        )
        st.plotly_chart(fig_q, use_container_width=True)

with col2:
    st.subheader("Quarantined Records")
    if not quarantine.empty:
        reasons = ["ALL"] + sorted(quarantine["reason_code"].dropna().unique().tolist())
        sel_reason = st.selectbox("Filter by reason_code", reasons)
        q_view = (
            quarantine
            if sel_reason == "ALL"
            else quarantine[quarantine["reason_code"] == sel_reason]
        )
        st.dataframe(
            q_view[["source_table", "record_id", "reason_code", "detail", "raw_payload"]],
            use_container_width=True,
            hide_index=True,
            height=300,
        )

st.divider()
st.subheader("Missing Sensor Periods (Gaps > 1h or > 10% Nulls)")
if sensor_gaps.empty:
    st.success("No missing sensor periods detected.")
else:
    st.dataframe(sensor_gaps, use_container_width=True, hide_index=True)

st.divider()
st.subheader("ETL Run History")
if etl_log.empty:
    st.info("No ETL run log entries found.")
else:
    st.dataframe(etl_log, use_container_width=True, hide_index=True)