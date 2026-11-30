from __future__ import annotations
from utils.ui import apply_custom_theme, render_page_header
"""Page 5: Sensors & Maintenance â€” rolling sensor trends, maintenance bands, sensor gaps."""


import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from etl.features import compute_weighted_defect_rate
from utils.data_access import load_table, render_demo_banner, render_sidebar_filters

render_page_header('Sensors Maintenance', 'Quality telemetry and statistical root-cause exploration.', '??')
render_demo_banner()

df_all = load_table("batch_analysis")
sensor_gaps = load_table("sensor_gaps")

if df_all.empty:
    st.error("No batch analysis data available.")
    st.stop()

df = render_sidebar_filters(df_all)
if df.empty:
    st.info("No batches match the current sidebar filters.")
    st.stop()

df["start_time"] = pd.to_datetime(df["start_time"])
machines = sorted(df["machine_id"].dropna().unique())
sel_machine = st.selectbox("Select Machine for Rolling Sensor Trend", machines)

m_df = df[df["machine_id"] == sel_machine].sort_values("start_time")

c1, c2 = st.columns(2)
with c1:
    fig_temp = go.Figure()
    fig_temp.add_trace(
        go.Scatter(
            x=m_df["start_time"],
            y=m_df["rolling_24h_mean_temp"],
            mode="lines",
            name="24h Rolling Mean Temp (Â°C)",
            line=dict(color="#ff7f0e", width=1.8),
        )
    )
    fig_temp.add_trace(
        go.Scatter(
            x=m_df["start_time"],
            y=m_df["rolling_7d_mean_temp"],
            mode="lines",
            name="7d Rolling Mean Temp (Â°C)",
            line=dict(color="#d62728", width=2.5),
        )
    )
    fig_temp.update_layout(
        title=f"{sel_machine} â€” Rolling Temperature (No Future Leakage)",
        xaxis_title="Batch Start Time",
        yaxis_title="Temperature (Â°C)",
        height=380,
    )
    st.plotly_chart(fig_temp, use_container_width=True)

with c2:
    fig_vib = go.Figure()
    fig_vib.add_trace(
        go.Scatter(
            x=m_df["start_time"],
            y=m_df["rolling_24h_mean_vib"],
            mode="lines",
            name="24h Rolling Mean Vib (mm/s)",
            line=dict(color="#1f77b4", width=1.8),
        )
    )
    fig_vib.add_trace(
        go.Scatter(
            x=m_df["start_time"],
            y=m_df["rolling_7d_mean_vib"],
            mode="lines",
            name="7d Rolling Mean Vib (mm/s)",
            line=dict(color="#9467bd", width=2.5),
        )
    )
    fig_vib.update_layout(
        title=f"{sel_machine} â€” Rolling Vibration (No Future Leakage)",
        xaxis_title="Batch Start Time",
        yaxis_title="Vibration (mm/s)",
        height=380,
    )
    st.plotly_chart(fig_vib, use_container_width=True)

st.divider()
st.subheader("Defect Rate by Time-Since-Maintenance Band")
band_order = ["0-7", "8-14", "15-30", "31+", "Never"]
by_band = compute_weighted_defect_rate(df, "maintenance_band")
by_band["maintenance_band"] = pd.Categorical(
    by_band["maintenance_band"], categories=band_order, ordered=True
)
by_band = by_band.sort_values("maintenance_band")

col_l, col_r = st.columns([1.2, 1])
with col_l:
    fig_band = px.bar(
        by_band,
        x="maintenance_band",
        y="defect_rate",
        text=by_band["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Maintenance Age Band (Days)",
        color="defect_rate",
        color_continuous_scale="OrRd",
    )
    fig_band.update_layout(yaxis_tickformat=".1%", height=360)
    st.plotly_chart(fig_band, use_container_width=True)

with col_r:
    st.dataframe(by_band, use_container_width=True, hide_index=True)

st.divider()
st.subheader("Sensor-Gap View (Batches with >1h Gaps or >10% Nulls)")
if sensor_gaps.empty:
    st.success("No sensor gaps recorded.")
else:
    st.dataframe(sensor_gaps, use_container_width=True, hide_index=True)


