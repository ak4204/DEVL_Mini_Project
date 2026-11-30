from __future__ import annotations
from utils.ui import apply_custom_theme, render_page_header
"""Page 6: Ranked Associations â€” statistical ranking, GLM confounding check, evidence CSV."""


import pandas as pd
import streamlit as st

from analysis.associations import rank_associations
from utils.data_access import load_table, render_demo_banner, render_sidebar_filters

render_page_header('Ranked Associations', 'Quality telemetry and statistical root-cause exploration.', '??')
render_demo_banner()

st.info(
    "**Important Statistical Caveat â€” Observed Association vs. Proven Cause:** "
    "The patterns below reflect observed statistical associations in historical batch data "
    "(including binomial GLM adjustment for confounding such as M03 running hotter). "
    "They are **not proven root causes** and require controlled engineering investigation before acting.",
    icon="âš ï¸",
)

df_all = load_table("batch_analysis")
if df_all.empty:
    st.error("No batch analysis data available.")
    st.stop()

df = render_sidebar_filters(df_all)
if df.empty:
    st.info("No batches match the current sidebar filters.")
    st.stop()

min_units = st.slider("Minimum units per factor level", 100, 2000, 500, 100)

# Use precomputed table if unfiltered, otherwise recompute dynamically on filtered slice
if len(df) == len(df_all) and min_units == 500:
    assoc_df = load_table("associations_ranked")
    if assoc_df.empty:
        assoc_df = rank_associations(df, min_units=min_units)
else:
    assoc_df = rank_associations(df, min_units=min_units)

if assoc_df.empty:
    st.warning("No factor levels meet the minimum units threshold.")
    st.stop()

display_cols = [
    c
    for c in [
        "rank",
        "pattern_id",
        "factor",
        "level",
        "rate",
        "units",
        "batches",
        "rate_ratio",
        "ci",
        "adj_p",
        "adjusted_or",
        "evidence_strength",
        "caveat",
    ]
    if c in assoc_df.columns
]

st.subheader("Ranked Investigation Priorities")
st.dataframe(assoc_df[display_cols], use_container_width=True, hide_index=True)

st.divider()
st.subheader("Inspect Supporting Batch Evidence")
pattern_options = assoc_df["pattern_id"].tolist()
sel_pattern = st.selectbox("Select a ranked pattern to inspect its batches", pattern_options)

sel_row = assoc_df[assoc_df["pattern_id"] == sel_pattern].iloc[0]
factor_col = str(sel_row["factor"])
level_val = str(sel_row["level"])

ev_cols = [
    c
    for c in [
        "batch_id",
        "product",
        "machine_id",
        "shift",
        "material_lot",
        "start_time",
        "units_produced",
        "defect_count",
        "defect_rate",
        "avg_temperature_C",
        "avg_vibration_mm_s",
        "time_since_last_maintenance",
        "maintenance_band",
        "temp_band",
        "vibration_spike",
    ]
    if c in df.columns
]
evidence_df = df[df[factor_col].astype(str) == level_val][ev_cols].sort_values(
    "defect_rate", ascending=False
)

st.caption(
    f"Showing **{len(evidence_df)}** batches where `{factor_col} == {level_val}` "
    f"(Rate: {sel_row['rate']:.2%}, Rate Ratio: {sel_row['rate_ratio']}x, "
    f"95% CI: {sel_row['ci']}, Adj. p: {sel_row['adj_p']:.3e})"
)

st.download_button(
    label="â¬‡ï¸ Download evidence CSV",
    data=evidence_df.to_csv(index=False).encode("utf-8"),
    file_name=f"{sel_pattern}.csv",
    mime="text/csv",
)

st.dataframe(evidence_df, use_container_width=True, hide_index=True, height=350)


