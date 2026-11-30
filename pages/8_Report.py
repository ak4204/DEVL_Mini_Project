from __future__ import annotations
from utils.ui import apply_custom_theme, render_page_header
"""Page 8: Auto-Generated Defect-Hotspot Report (.md & .pdf export)."""


import datetime
from typing import List

import pandas as pd
import streamlit as st
from fpdf import FPDF

from analysis.associations import rank_associations
from etl.features import compute_weighted_defect_rate
from utils.data_access import load_table, render_demo_banner, render_sidebar_filters

render_page_header('Report', 'Quality telemetry and statistical root-cause exploration.', '??')
render_demo_banner()

df_all = load_table("batch_analysis")
df_targets = load_table("quality_targets")
val_sum = load_table("validation_summary")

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

assoc_df = (
    load_table("associations_ranked")
    if len(df) == len(df_all)
    else rank_associations(df, min_units=500)
)
by_machine = compute_weighted_defect_rate(df, "machine_id").sort_values(
    "defect_rate", ascending=False
)
by_shift = compute_weighted_defect_rate(df, "shift").sort_values(
    "defect_rate", ascending=False
)
by_lot = compute_weighted_defect_rate(df, "material_lot").sort_values(
    "defect_rate", ascending=False
)


def _build_markdown_report() -> str:
    lines: List[str] = [
        "# Manufacturing Defect Root-Cause & Hotspot Report",
        f"_Generated: {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_",
        "",
        "## 1. Executive Summary",
        f"- **Batches Analyzed:** {total_batches:,}",
        f"- **Total Units Inspected:** {total_units:,}",
        f"- **Total Defects:** {total_defects:,}",
        f"- **Overall Weighted Defect Rate:** {overall_rate:.2%} (vs. avg target {avg_target:.2%})",
        "",
        "## 2. Top Ranked Defect Associations",
        "| Rank | Factor | Level | Rate | Units | Batches | Rate Ratio | 95% CI | Adj. p | Adj. OR | Strength |",
        "|---:|---|---|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    if not assoc_df.empty:
        for _, r in assoc_df.head(8).iterrows():
            adj_or_str = f"{r['adjusted_or']:.2f}" if pd.notna(r["adjusted_or"]) else "N/A"
            lines.append(
                f"| {int(r['rank'])} | {r['factor']} | {r['level']} | {r['rate']:.2%} | "
                f"{int(r['units']):,} | {int(r['batches'])} | {r['rate_ratio']:.2f}x | "
                f"{r['ci']} | {r['adj_p']:.2e} | {adj_or_str} | {r['evidence_strength']} |"
            )

    lines.extend(
        [
            "",
            "## 3. Summary by Machine, Shift, and Material Lot",
            f"- **Highest-defect Machine:** {by_machine.iloc[0]['machine_id']} "
            f"({by_machine.iloc[0]['defect_rate']:.2%}, "
            f"{int(by_machine.iloc[0]['total_defects']):,}/{int(by_machine.iloc[0]['total_units']):,} units)",
            f"- **Highest-defect Shift:** {by_shift.iloc[0]['shift']} "
            f"({by_shift.iloc[0]['defect_rate']:.2%}, "
            f"{int(by_shift.iloc[0]['total_defects']):,}/{int(by_shift.iloc[0]['total_units']):,} units)",
            f"- **Highest-defect Material Lot:** {by_lot.iloc[0]['material_lot']} "
            f"({by_lot.iloc[0]['defect_rate']:.2%}, "
            f"{int(by_lot.iloc[0]['total_defects']):,}/{int(by_lot.iloc[0]['total_units']):,} units)",
            "",
            "## 4. Data Quality Summary",
        ]
    )
    if not val_sum.empty:
        for _, v in val_sum.iterrows():
            lines.append(
                f"- **{v['check_name']}**: {v['status']} "
                f"({int(v['issues_found'])} issues across {int(v['records_checked']):,} records)"
            )

    lines.extend(
        [
            "",
            "## 5. Recommendations for Controlled Investigation",
            "1. Audit calibration, thermal stability, and vibration damping on **M03**.",
            "2. Review **Night shift** operating procedures, ambient temperature control, and staffing.",
            "3. Inspect **LOT-002** (SupplierBeta, Grade C) incoming moisture and hardness tolerances.",
            "4. Enforce preventive maintenance intervals before machines exceed **30 days** since service.",
            "",
            "## 6. Methodological Caveats",
            "- **Association != Causation:** All ranked patterns are observed statistical associations, not proven root causes.",
            "- **Synthetic Data:** Dataset was simulated with planted signals and realistic noise for analytical validation.",
        ]
    )
    return "\n".join(lines)


def _build_pdf_bytes(md_text: str) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in md_text.splitlines():
        clean = (
            line.replace("**", "")
            .replace("_", "")
            .encode("latin-1", errors="replace")
            .decode("latin-1")
        )
        pdf.set_x(pdf.l_margin)
        if not clean.strip():
            pdf.ln(3)
        elif clean.startswith("# "):
            pdf.set_font("Helvetica", style="B", size=14)
            pdf.multi_cell(pdf.epw, 7, clean[2:], new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
            pdf.set_font("Helvetica", size=10)
        elif clean.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", style="B", size=12)
            pdf.multi_cell(pdf.epw, 6, clean[3:], new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=10)
        else:
            pdf.multi_cell(pdf.epw, 5, clean, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


report_md = _build_markdown_report()

col_dl1, col_dl2, _ = st.columns([1, 1, 3])
with col_dl1:
    st.download_button(
        "â¬‡ï¸ Download Report (.md)",
        data=report_md.encode("utf-8"),
        file_name="defect_hotspot_report.md",
        mime="text/markdown",
    )
with col_dl2:
    st.download_button(
        "â¬‡ï¸ Download Report (.pdf)",
        data=_build_pdf_bytes(report_md),
        file_name="defect_hotspot_report.pdf",
        mime="application/pdf",
    )

st.divider()
st.markdown(report_md)


