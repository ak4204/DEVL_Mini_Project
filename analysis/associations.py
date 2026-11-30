"""Association ranking, binomial GLM confounding control, and traceable evidence CSVs."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy.stats import chi2_contingency

CAVEAT_TEXT = "Observed association - not proven cause; needs controlled investigation."
DEFAULT_FACTORS = [
    "machine_id",
    "shift",
    "material_lot",
    "product",
    "maintenance_band",
    "temp_band",
    "vibration_spike",
]


def _benjamini_hochberg(p_values: List[float]) -> List[float]:
    """Adjust p-values using the Benjamini-Hochberg FDR procedure."""
    n = len(p_values)
    if n == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [0.0] * n
    prev = 1.0
    for rank_rev, (orig_idx, p) in enumerate(reversed(indexed)):
        rank = n - rank_rev
        val = min(prev, p * n / rank)
        adj[orig_idx] = min(1.0, max(0.0, val))
        prev = adj[orig_idx]
    return adj


def _fit_binomial_glm(df: pd.DataFrame) -> Dict[str, float]:
    """Fit binomial GLM defect ~ machine + shift + lot + product + temp + maintenance.

    Returns a mapping from (factor, level) string key -> adjusted odds ratio.
    """
    glm_df = df.copy()
    required = [
        "defect_count",
        "units_produced",
        "machine_id",
        "shift",
        "material_lot",
        "product",
        "avg_temperature_C",
        "time_since_last_maintenance",
    ]
    glm_df = glm_df.dropna(subset=["defect_count", "units_produced", "avg_temperature_C"])
    if "time_since_last_maintenance" in glm_df.columns:
        glm_df["time_since_last_maintenance"] = glm_df[
            "time_since_last_maintenance"
        ].fillna(glm_df["time_since_last_maintenance"].median())

    if len(glm_df) < 15:
        return {}

    glm_df["non_defects"] = (glm_df["units_produced"] - glm_df["defect_count"]).clip(lower=0)
    formula = (
        "defect_count + non_defects ~ C(machine_id) + C(shift) + C(material_lot) "
        "+ C(product) + avg_temperature_C + time_since_last_maintenance"
    )
    try:
        model = smf.glm(formula=formula, data=glm_df, family=sm.families.Binomial()).fit()
    except Exception:
        return {}

    or_map: Dict[str, float] = {}
    for factor in ["machine_id", "shift", "material_lot", "product"]:
        levels = sorted(glm_df[factor].dropna().astype(str).unique())
        if levels:
            or_map[f"{factor}::{levels[0]}"] = 1.0  # reference level
        for lvl in levels[1:]:
            param_name = f"C({factor})[T.{lvl}]"
            if param_name in model.params:
                or_map[f"{factor}::{lvl}"] = round(float(np.exp(model.params[param_name])), 3)
    return or_map


def rank_associations(
    df_analysis: pd.DataFrame,
    factors: Optional[List[str]] = None,
    min_units: int = 500,
    evidence_dir: Optional[Path] = None,
) -> pd.DataFrame:
    """Rank factor levels by defect rate ratio, chi-square adj. p-value, and GLM adjusted OR.

    Drops groups with total units < min_units.
    Optionally writes evidence/<pattern_id>.csv for each ranked pattern.
    """
    factors = factors or DEFAULT_FACTORS
    df = df_analysis.copy()
    if df.empty:
        return pd.DataFrame()

    or_map = _fit_binomial_glm(df)
    total_units_all = int(df["units_produced"].sum())
    total_defects_all = int(df["defect_count"].sum())

    candidates = []
    for factor in factors:
        if factor not in df.columns:
            continue
        for level, grp in df.groupby(factor, dropna=False):
            level_str = str(level)
            units = int(grp["units_produced"].sum())
            if units < min_units or units >= total_units_all:
                continue

            defects = int(grp["defect_count"].sum())
            non_defects = units - defects
            batches = int(grp["batch_id"].nunique())

            rest_units = total_units_all - units
            rest_defects = total_defects_all - defects
            rest_non_defects = rest_units - rest_defects
            if rest_units <= 0:
                continue

            rate = defects / units
            rest_rate = rest_defects / rest_units

            # Haldane-Anscombe correction if any cell is 0
            d1 = defects + (0.5 if defects == 0 or rest_defects == 0 else 0.0)
            n1 = units + (1.0 if defects == 0 or rest_defects == 0 else 0.0)
            d0 = rest_defects + (0.5 if defects == 0 or rest_defects == 0 else 0.0)
            n0 = rest_units + (1.0 if defects == 0 or rest_defects == 0 else 0.0)

            rate_ratio = (d1 / n1) / (d0 / n0)
            se_log_rr = math.sqrt(max(0.0, (1.0 / d1) - (1.0 / n1) + (1.0 / d0) - (1.0 / n0)))
            ci_low = math.exp(math.log(rate_ratio) - 1.96 * se_log_rr)
            ci_high = math.exp(math.log(rate_ratio) + 1.96 * se_log_rr)

            table = np.array([[defects, max(0, non_defects)], [rest_defects, max(0, rest_non_defects)]])
            try:
                _, p_val, _, _ = chi2_contingency(table, correction=False)
            except Exception:
                p_val = 1.0

            adj_or = or_map.get(f"{factor}::{level_str}", np.nan)
            candidates.append(
                {
                    "factor": factor,
                    "level": level_str,
                    "rate": round(rate, 5),
                    "rest_rate": round(rest_rate, 5),
                    "units": units,
                    "batches": batches,
                    "defects": defects,
                    "rate_ratio": round(rate_ratio, 3),
                    "ci_lower": round(ci_low, 3),
                    "ci_upper": round(ci_high, 3),
                    "ci": f"[{ci_low:.2f}, {ci_high:.2f}]",
                    "p_value": float(p_val),
                    "adjusted_or": adj_or,
                }
            )

    if not candidates:
        return pd.DataFrame()

    res = pd.DataFrame(candidates)
    res["adj_p"] = _benjamini_hochberg(res["p_value"].tolist())

    def _strength(row: pd.Series) -> str:
        if row["adj_p"] < 0.01 and (row["rate_ratio"] >= 1.25 or row["rate_ratio"] <= 0.80):
            return "Strong"
        if row["adj_p"] < 0.05 and (row["rate_ratio"] >= 1.10 or row["rate_ratio"] <= 0.90):
            return "Moderate"
        return "Weak"

    res["evidence_strength"] = res.apply(_strength, axis=1)
    res["caveat"] = CAVEAT_TEXT

    # Rank by highest elevated risk & statistical significance
    res = res.sort_values(
        by=["rate_ratio", "adj_p"], ascending=[False, True]
    ).reset_index(drop=True)
    res.insert(0, "rank", range(1, len(res) + 1))
    res.insert(
        1,
        "pattern_id",
        res.apply(
            lambda r: f"PAT-{r['rank']:02d}-{r['factor']}-{r['level']}".replace(" ", "_")
            .replace("(", "")
            .replace(")", "")
            .replace(">", "gt")
            .replace("<", "lt"),
            axis=1,
        ),
    )

    if evidence_dir is not None:
        evidence_dir.mkdir(parents=True, exist_ok=True)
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
        for _, row in res.iterrows():
            mask = df[row["factor"]].astype(str) == str(row["level"])
            sub = df.loc[mask, ev_cols].sort_values("defect_rate", ascending=False)
            sub.to_csv(evidence_dir / f"{row['pattern_id']}.csv", index=False)

    return res
