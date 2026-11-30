from __future__ import annotations
"""Page 1: Overview - KPI cards, weekly defect trend, and inspection outcomes."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.data_access import load_table, render_demo_banner, render_sidebar_filters
from utils.ui import apply_custom_theme, render_page_header

apply_custom_theme()
render_page_header(
    title="Executive Quality Overview",
    subtitle="Real-time plant defect monitoring, production volume, and target variance across all facilities.",
)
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
        line=dict(color="#00ed64", width=3, shape="spline"),
        marker=dict(size=7, color="#00ed64", line=dict(width=2, color="#001e2b")),
        fill="tozeroy",
        fillcolor="rgba(0, 237, 100, 0.07)",
        customdata=weekly[["total_defects", "total_units", "n_batches"]],
        hovertemplate=(
            "<b>Week:</b> %{x|%Y-%m-%d}<br>"
            "<b>Defect Rate:</b> %{y:.2%}<br>"
            "<b>Defects:</b> %{customdata[0]:,} / %{customdata[1]:,} units<br>"
            "<b>Batches:</b> %{customdata[2]}<extra></extra>"
        ),
    )
)
fig_trend.add_hline(
    y=avg_target,
    line_dash="dot",
    line_color="#ef4444",
    line_width=2,
    annotation_text=f"Quality Ceiling ({avg_target:.2%})",
    annotation_position="bottom right",
    annotation_font=dict(color="#f87171"),
)
fig_trend.update_layout(
    title=dict(text="<b>Weekly Defect Rate Trajectory</b>", font=dict(size=16, color="#ffffff")),
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,20,30,0.5)",
    xaxis=dict(showgrid=True, gridcolor="rgba(0,237,100,0.08)", title="Production Week"),
    yaxis=dict(showgrid=True, gridcolor="rgba(0,237,100,0.08)", tickformat=".1%", title="Defect Rate"),
    height=380,
    margin=dict(l=20, r=20, t=40, b=20),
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
        title="<b>Inspection Outcomes by Product</b>",
        color_discrete_map={"PASS": "#00ed64", "REWORK": "#f59e0b", "FAIL": "#ef4444"},
    )
    fig_out.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,20,30,0.5)",
        xaxis=dict(showgrid=False),
        yaxis=dict(gridcolor="rgba(0,237,100,0.08)"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=10, r=10, t=40, b=10),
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
        title="<b>Defect Rate vs Product</b>",
        color="defect_rate",
        color_continuous_scale=[[0, "#023430"], [0.5, "#00a845"], [1, "#00ed64"]],
    )
    fig_prod.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,20,30,0.5)",
        yaxis=dict(tickformat=".1%", gridcolor="rgba(0,237,100,0.08)"),
        xaxis=dict(showgrid=False),
        showlegend=False,
        margin=dict(l=10, r=10, t=40, b=10),
    )
    st.plotly_chart(fig_prod, use_container_width=True)