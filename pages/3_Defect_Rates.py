from __future__ import annotations
"""Page 3: Defect Rates - weighted defect rates with explicit denominators & targets."""

import pandas as pd
import plotly.express as px
import streamlit as st

from etl.features import compute_weighted_defect_rate
from utils.data_access import load_table, render_demo_banner, render_sidebar_filters
from utils.ui import apply_custom_theme, render_page_header

apply_custom_theme()
render_page_header(
    title="Defect Rates",
    subtitle="Weighted defect rates by product, machine, shift, material lot, and time period.",
)
render_demo_banner()

df_all = load_table("batch_analysis")
df_targets = load_table("quality_targets")
df_materials = load_table("material_lots")

if df_all.empty:
    st.error("No batch analysis data available.")
    st.stop()

df = render_sidebar_filters(df_all)
if df.empty:
    st.info("No batches match the current sidebar filters.")
    st.stop()

avg_target = (
    float(df_targets["acceptable_defect_rate"].mean())
    if not df_targets.empty
    else 0.04
)

MG_SCALE = [[0, "#023430"], [0.5, "#00a845"], [1, "#00ed64"]]
LAYOUT_BASE = dict(
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,20,30,0.5)",
    yaxis=dict(tickformat=".1%", gridcolor="rgba(0,237,100,0.08)"),
    xaxis=dict(showgrid=False),
    margin=dict(l=10, r=10, t=40, b=10),
)

tabs = st.tabs(["Product", "Machine", "Shift", "Material Lot", "Time Period (Weekly)"])

with tabs[0]:
    t_prod = compute_weighted_defect_rate(df, "product")
    if not df_targets.empty:
        t_prod = t_prod.merge(df_targets, on="product", how="left")
        t_prod["delta_vs_target"] = t_prod["defect_rate"] - t_prod["acceptable_defect_rate"]
    t_prod = t_prod.sort_values("defect_rate", ascending=False)
    fig = px.bar(
        t_prod, x="product", y="defect_rate",
        text=t_prod["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Product",
        color="defect_rate", color_continuous_scale=MG_SCALE,
    )
    fig.update_layout(**LAYOUT_BASE, showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(t_prod, use_container_width=True, hide_index=True)

with tabs[1]:
    t_mach = compute_weighted_defect_rate(df, "machine_id").sort_values("defect_rate", ascending=False)
    t_mach["target"] = avg_target
    t_mach["delta_vs_target"] = t_mach["defect_rate"] - avg_target
    fig = px.bar(
        t_mach, x="machine_id", y="defect_rate",
        text=t_mach["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Machine",
        color="defect_rate", color_continuous_scale=MG_SCALE,
    )
    fig.add_hline(y=avg_target, line_dash="dash", line_color="#ef4444", line_width=1.5,
                  annotation_text="Target", annotation_font=dict(color="#f87171"))
    fig.update_layout(**LAYOUT_BASE)
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(t_mach, use_container_width=True, hide_index=True)

with tabs[2]:
    t_shift = compute_weighted_defect_rate(df, "shift").sort_values("defect_rate", ascending=False)
    t_shift["target"] = avg_target
    t_shift["delta_vs_target"] = t_shift["defect_rate"] - avg_target
    fig = px.bar(
        t_shift, x="shift", y="defect_rate",
        text=t_shift["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Shift",
        color="defect_rate", color_continuous_scale=MG_SCALE,
    )
    fig.add_hline(y=avg_target, line_dash="dash", line_color="#ef4444", line_width=1.5)
    fig.update_layout(**LAYOUT_BASE, showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(t_shift, use_container_width=True, hide_index=True)

with tabs[3]:
    t_lot = compute_weighted_defect_rate(df, "material_lot")
    if not df_materials.empty:
        t_lot = t_lot.merge(df_materials, left_on="material_lot", right_on="lot_id", how="left")
    t_lot["target"] = avg_target
    t_lot["delta_vs_target"] = t_lot["defect_rate"] - avg_target
    t_lot = t_lot.sort_values("defect_rate", ascending=False)
    fig = px.bar(
        t_lot, x="material_lot", y="defect_rate",
        text=t_lot["defect_rate"].map(lambda v: f"{v:.2%}"),
        title="Weighted Defect Rate by Material Lot",
        color="defect_rate", color_continuous_scale=MG_SCALE,
    )
    fig.add_hline(y=avg_target, line_dash="dash", line_color="#ef4444", line_width=1.5)
    fig.update_layout(**LAYOUT_BASE, showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(t_lot, use_container_width=True, hide_index=True)

with tabs[4]:
    df_w = df.copy()
    df_w["start_time"] = pd.to_datetime(df_w["start_time"])
    df_w["week_start"] = df_w["start_time"].dt.to_period("W").apply(lambda r: r.start_time)
    t_week = compute_weighted_defect_rate(df_w, "week_start").sort_values("week_start")
    t_week["target"] = avg_target
    t_week["delta_vs_target"] = t_week["defect_rate"] - avg_target
    fig = px.line(t_week, x="week_start", y="defect_rate", markers=True,
                  title="Weekly Weighted Defect Rate")
    fig.update_traces(line=dict(color="#00ed64", width=2.5), marker=dict(color="#00ed64", size=7))
    fig.add_hline(y=avg_target, line_dash="dash", line_color="#ef4444", line_width=1.5)
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,20,30,0.5)",
        yaxis=dict(tickformat=".1%", gridcolor="rgba(0,237,100,0.08)"),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(t_week, use_container_width=True, hide_index=True)