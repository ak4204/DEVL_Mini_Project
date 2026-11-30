"""Page 1: Overview — KPI cards, weekly defect trend, and inspection outcomes."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.data_access import load_table, render_demo_banner, render_sidebar_filters

st.title("📊 Quality Overview")
render_demo_banner()

df_all = load_table("batch_analysis")
df_targets = load_table("quality_targets")

if df_all.empty:
    st.error("No batch analysis data available.")
    st.stop()

df = render_sidebar_filters(df_all)
if df.empty:
    st.info("No batches match the current sidebar filters.")
    st.stop()

total_batches = int(df["batch_id"].nunique())
total_units = int(df["units_produced"].sum())
total_defects = int(df["defect_count"].sum())
overall_rate = total_defects / total_units if total_units > 0 else 0.0
avg_target = (
    float(df_targets["acceptable_defect_rate"].mean())
    if not df_targets.empty
    else 0.04
)
delta_vs_target = overall_rate - avg_target

c1, c2, c3, c4 = st.columns(4)
c1.metric("Batches", f"{total_batches:,}")
c2.metric("Units Inspected", f"{total_units:,}")
c3.metric("Total Defects", f"{total_defects:,}")
c4.metric(
    "Overall Defect Rate",
    f"{overall_rate:.2%}",
    delta=f"{delta_vs_target:+.2%} vs target ({avg_target:.2%})",
    delta_color="inverse",
)

st.divider()

# Weekly weighted defect rate trend
df_w = df.copy()
df_w["start_time"] = pd.to_datetime(df_w["start_time"])
df_w["week_start"] = df_w["start_time"].dt.to_period("W").apply(lambda r: r.start_time)
weekly = (
    df_w.groupby("week_start", as_index=False)
    .agg(
        total_units=("units_produced", "sum"),
        total_defects=("defect_count", "sum"),
        n_batches=("batch_id", "count"),
    )
    .sort_values("week_start")
)
weekly["defect_rate"] = weekly["total_defects"] / weekly["total_units"]

fig_trend = go.Figure()
fig_trend.add_trace(
    go.Scatter(
        x=weekly["week_start"],
        y=weekly["defect_rate"],
        mode="lines+markers",
        name="Weekly Weighted Defect Rate",
        line=dict(color="#1f77b4", width=2.5),
        customdata=weekly[["total_defects", "total_units", "n_batches"]],
        hovertemplate=(
            "Week: %{x|%Y-%m-%d}<br>"
            "Defect Rate: %{y:.2%}<br>"
            "Defects: %{customdata[0]:,} / %{customdata[1]:,} units<br>"
            "Batches: %{customdata[2]}<extra></extra>"
        ),
    )
)
fig_trend.add_hline(
    y=avg_target,
    line_dash="dash",
    line_color="#d62728",
    annotation_text=f"Avg Target ({avg_target:.2%})",
)
fig_trend.update_layout(
    title="Weekly Weighted Defect Rate Trend",
    xaxis_title="Week",
    yaxis_title="Defect Rate",
    yaxis_tickformat=".1%",
    height=400,
)
st.plotly_chart(fig_trend, use_container_width=True)

# Inspection outcome distribution by product
col_l, col_r = st.columns(2)
with col_l:
    outcome_counts = (
        df.groupby(["product", "inspection_label"], as_index=False)
        .agg(batches=("batch_id", "count"))
    )
    fig_out = px.bar(
        outcome_counts,
        x="product",
        y="batches",
        color="inspection_label",
        barmode="group",
        title="Inspection Outcomes by Product",
        color_discrete_map={"PASS": "#2ca02c", "REWORK": "#ff7f0e", "FAIL": "#d62728"},
    )
    st.plotly_chart(fig_out, use_container_width=True)

with col_r:
    by_prod = (
        df.groupby("product", as_index=False)
        .agg(
            n_batches=("batch_id", "count"),
            total_units=("units_produced", "sum"),
            total_defects=("defect_count", "sum"),
        )
    )
    by_prod["defect_rate"] = by_prod["total_defects"] / by_prod["total_units"]
    if not df_targets.empty:
        by_prod = by_prod.merge(df_targets, on="product", how="left")
    fig_prod = px.bar(
        by_prod,
        x="product",
        y="defect_rate",
        text=by_prod["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Product",
        color="product",
    )
    fig_prod.update_layout(yaxis_tickformat=".1%", showlegend=False)
    st.plotly_chart(fig_prod, use_container_width=True)
