from __future__ import annotations
"""Page 4: Hotspots - Machine x Shift weighted heatmap & top-10 combos with min-sample guard."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from etl.features import compute_weighted_defect_rate
from utils.data_access import load_table, render_demo_banner, render_sidebar_filters
from utils.ui import apply_custom_theme, render_page_header

apply_custom_theme()
render_page_header(
    title="Defect Hotspots",
    subtitle="Machine x Shift weighted heatmap and top-10 worst combinations with sample-size guard.",
)
render_demo_banner()

df_all = load_table("batch_analysis")
if df_all.empty:
    st.error("No batch analysis data available.")
    st.stop()

df = render_sidebar_filters(df_all)
if df.empty:
    st.info("No batches match the current sidebar filters.")
    st.stop()

min_units = st.slider(
    "Minimum units threshold (sample-size guard)",
    min_value=100, max_value=2000, value=400, step=100,
)

# Machine x Shift weighted heatmap
ms_df = compute_weighted_defect_rate(df, ["machine_id", "shift"])
pivot_rate = ms_df.pivot(index="machine_id", columns="shift", values="defect_rate")
pivot_units = ms_df.pivot(index="machine_id", columns="shift", values="total_units")

# Apply min-sample mask
masked_rate = pivot_rate.where(pivot_units >= min_units)

text_grid = []
for m in masked_rate.index:
    row_txt = []
    for s in masked_rate.columns:
        r = masked_rate.loc[m, s]
        u = pivot_units.loc[m, s] if m in pivot_units.index and s in pivot_units.columns else 0
        if pd.isna(r):
            row_txt.append(f"Low N ({int(u) if u == u else 0})")
        else:
            row_txt.append(f"{r:.2%}<br>({int(u):,} u)")
    text_grid.append(row_txt)

fig_hm = go.Figure(
    data=go.Heatmap(
        z=masked_rate.values,
        x=list(masked_rate.columns),
        y=list(masked_rate.index),
        text=text_grid,
        texttemplate="%{text}",
        colorscale=[[0, "#023430"], [0.4, "#00a845"], [0.7, "#00ed64"], [1, "#ef4444"]],
        colorbar=dict(title="Defect Rate", tickformat=".1%"),
    )
)
fig_hm.update_layout(
    title=f"Machine x Shift Weighted Defect Rate (min_units >= {min_units})",
    xaxis_title="Shift",
    yaxis_title="Machine",
    height=420,
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,20,30,0.5)",
)
st.plotly_chart(fig_hm, use_container_width=True)

st.divider()
st.subheader("Top-10 Hotspot Combinations (Machine x Shift x Material Lot)")
combos = compute_weighted_defect_rate(df, ["machine_id", "shift", "material_lot"])
combos_guarded = (
    combos[combos["total_units"] >= min_units]
    .sort_values("defect_rate", ascending=False)
    .head(10)
    .reset_index(drop=True)
)
if combos_guarded.empty:
    st.info(f"No combinations meet the minimum threshold of {min_units} units.")
else:
    st.dataframe(combos_guarded, use_container_width=True, hide_index=True)