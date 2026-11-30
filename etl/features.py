"""Feature engineering for batch-level defect root-cause analysis (leakage-free)."""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd


def compute_weighted_defect_rate(
    df: pd.DataFrame, group_cols: str | Sequence[str]
) -> pd.DataFrame:
    """Compute units-weighted defect rate = SUM(defect_count) / SUM(units_produced).

    Always returns explicit numerator (total_defects) and denominator (total_units, n_batches).
    """
    cols = [group_cols] if isinstance(group_cols, str) else list(group_cols)
    if df.empty:
        return pd.DataFrame(
            columns=cols + ["n_batches", "total_units", "total_defects", "defect_rate"]
        )

    grouped = (
        df.groupby(cols, dropna=False, as_index=False)
        .agg(
            n_batches=("batch_id", "count"),
            total_units=("units_produced", "sum"),
            total_defects=("defect_count", "sum"),
        )
    )
    grouped["defect_rate"] = np.where(
        grouped["total_units"] > 0,
        grouped["total_defects"] / grouped["total_units"],
        0.0,
    )
    return grouped


def categorize_maintenance_band(days: float, never_maintained: bool = False) -> str:
    """Bucket time_since_last_maintenance into operational bands."""
    if never_maintained or pd.isna(days):
        return "Never"
    if days <= 7:
        return "0-7"
    if days <= 14:
        return "8-14"
    if days <= 30:
        return "15-30"
    return "31+"


def compute_maintenance_features(
    df_batches: pd.DataFrame, df_maintenance: pd.DataFrame
) -> pd.DataFrame:
    """Compute leakage-free time_since_last_maintenance (days), never_maintained flag, and band.

    Uses only maintenance events strictly BEFORE batch start_time.
    If a machine has no earlier maintenance event, sets time_since_last_maintenance = NaN
    and never_maintained = True (never 999).
    """
    b = df_batches.copy()
    m = df_maintenance.copy()
    b["_start_dt"] = pd.to_datetime(b["start_time"])
    m["_maint_dt"] = pd.to_datetime(m["maintenance_date"])

    days_out = []
    never_out = []
    bands_out = []

    for _, row in b.iterrows():
        bstart = row["_start_dt"]
        prior = m[(m["machine_id"] == row["machine_id"]) & (m["_maint_dt"] < bstart)]
        if prior.empty:
            days_out.append(np.nan)
            never_out.append(True)
            bands_out.append("Never")
        else:
            last_dt = prior["_maint_dt"].max()
            days_val = round((bstart - last_dt).total_seconds() / 86400.0, 2)
            days_out.append(days_val)
            never_out.append(False)
            bands_out.append(categorize_maintenance_band(days_val, False))

    return pd.DataFrame(
        {
            "batch_id": b["batch_id"].values,
            "time_since_last_maintenance": days_out,
            "never_maintained": never_out,
            "maintenance_band": bands_out,
        }
    )


def compute_rolling_sensor_features(
    df_batches: pd.DataFrame, df_sensors: pd.DataFrame
) -> pd.DataFrame:
    """Compute leakage-free 24h and 7d rolling sensor mean/std per machine before batch end_time."""
    b = df_batches[["batch_id", "machine_id", "end_time"]].copy()
    b["_end_dt"] = pd.to_datetime(b["end_time"])

    s = df_sensors.copy()
    s["_ts"] = pd.to_datetime(s["timestamp"])

    # Pre-index sensor readings by machine for fast slicing
    sensors_by_machine = {
        mid: grp.sort_values("_ts") for mid, grp in s.groupby("machine_id")
    }

    rows = []
    for _, brow in b.iterrows():
        bid = brow["batch_id"]
        mid = brow["machine_id"]
        end_dt = brow["_end_dt"]

        m_df = sensors_by_machine.get(mid)
        if m_df is None or m_df.empty:
            rows.append({"batch_id": bid})
            continue

        # Strictly before batch end_time (no future leakage)
        before_end = m_df[m_df["_ts"] < end_dt]
        w7 = before_end[before_end["_ts"] >= end_dt - pd.Timedelta(days=7)]
        w24 = before_end[before_end["_ts"] >= end_dt - pd.Timedelta(hours=24)]

        rows.append(
            {
                "batch_id": bid,
                "rolling_7d_mean_temp": w7["temperature_C"].mean(),
                "rolling_7d_std_temp": w7["temperature_C"].std(ddof=1)
                if w7["temperature_C"].notna().sum() > 1
                else 0.0,
                "rolling_7d_mean_vib": w7["vibration_mm_s"].mean(),
                "rolling_7d_std_vib": w7["vibration_mm_s"].std(ddof=1)
                if w7["vibration_mm_s"].notna().sum() > 1
                else 0.0,
                "rolling_7d_mean_pressure": w7["pressure_bar"].mean(),
                "rolling_24h_mean_temp": w24["temperature_C"].mean(),
                "rolling_24h_std_temp": w24["temperature_C"].std(ddof=1)
                if w24["temperature_C"].notna().sum() > 1
                else 0.0,
                "rolling_24h_mean_vib": w24["vibration_mm_s"].mean(),
                "rolling_24h_std_vib": w24["vibration_mm_s"].std(ddof=1)
                if w24["vibration_mm_s"].notna().sum() > 1
                else 0.0,
                "rolling_24h_mean_pressure": w24["pressure_bar"].mean(),
            }
        )

    return pd.DataFrame(rows)


def build_batch_analysis(
    df_batches: pd.DataFrame,
    df_inspections: pd.DataFrame,
    df_materials: pd.DataFrame,
    df_maintenance: pd.DataFrame,
    df_sensors: pd.DataFrame,
    df_quality_targets: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build the master batch_analysis table combining all engineered features."""
    maint_feat = compute_maintenance_features(df_batches, df_maintenance)
    rolling_feat = compute_rolling_sensor_features(df_batches, df_sensors)

    # Batch-level sensor averages
    batch_avg = (
        df_sensors.groupby("batch_id")[
            ["temperature_C", "pressure_bar", "vibration_mm_s", "humidity_pct"]
        ]
        .mean()
        .reset_index()
        .rename(
            columns={
                "temperature_C": "avg_temperature_C",
                "pressure_bar": "avg_pressure_bar",
                "vibration_mm_s": "avg_vibration_mm_s",
                "humidity_pct": "avg_humidity_pct",
            }
        )
    )

    # Machine-level anomaly thresholds
    vib_p90 = (
        df_sensors.groupby("machine_id")["vibration_mm_s"]
        .quantile(0.90)
        .reset_index(name="_vib_p90")
    )
    temp_stats = (
        df_sensors.groupby("machine_id")["temperature_C"]
        .agg(["mean", "std"])
        .reset_index()
        .rename(columns={"mean": "_t_mean", "std": "_t_std"})
    )
    s_flag = df_sensors.merge(vib_p90, on="machine_id", how="left").merge(
        temp_stats, on="machine_id", how="left"
    )
    s_flag["vibration_spike"] = (
        s_flag["vibration_mm_s"] > s_flag["_vib_p90"]
    ).astype(int)
    s_flag["temp_anomaly"] = (
        (s_flag["temperature_C"] - s_flag["_t_mean"]).abs() > 2 * s_flag["_t_std"]
    ).astype(int)
    batch_flags = (
        s_flag.groupby("batch_id")[["vibration_spike", "temp_anomaly"]]
        .max()
        .reset_index()
    )

    df = (
        df_batches.merge(df_inspections, on="batch_id", how="inner")
        .merge(df_materials, left_on="material_lot", right_on="lot_id", how="left")
        .merge(maint_feat, on="batch_id", how="left")
        .merge(rolling_feat, on="batch_id", how="left")
        .merge(batch_avg, on="batch_id", how="left")
        .merge(batch_flags, on="batch_id", how="left")
    )
    if df_quality_targets is not None and not df_quality_targets.empty:
        df = df.merge(df_quality_targets, on="product", how="left")

    df["start_time"] = pd.to_datetime(df["start_time"])
    df["end_time"] = pd.to_datetime(df["end_time"])
    df["defect_rate"] = np.where(
        df["units_produced"] > 0, df["defect_count"] / df["units_produced"], 0.0
    )
    df["week"] = df["start_time"].dt.isocalendar().week.astype(int)
    df["month"] = df["start_time"].dt.month.astype(int)
    df[["vibration_spike", "temp_anomaly"]] = (
        df[["vibration_spike", "temp_anomaly"]].fillna(0).astype(int)
    )

    def _temp_band(t: float) -> str:
        if pd.isna(t):
            return "Unknown"
        if t < 70.0:
            return "Low (<70C)"
        if t > 100.0:
            return "High (>100C)"
        return "Normal (70-100C)"

    df["temp_band"] = df["avg_temperature_C"].apply(_temp_band)
    return df.reset_index(drop=True)
