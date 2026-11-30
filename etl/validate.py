"""Data validation and quarantine logic for manufacturing datasets."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Tuple

import pandas as pd

BATCH_ID_PATTERN = re.compile(r"^BATCH-\d{8}-\d{3}$")
VALID_INSPECTION_LABELS = {"PASS", "REWORK", "FAIL"}
SENSOR_RANGES: Dict[str, Tuple[float, float]] = {
    "temperature_C": (50.0, 130.0),
    "pressure_bar": (0.5, 12.0),
    "vibration_mm_s": (0.0, 20.0),
    "humidity_pct": (20.0, 90.0),
}
SENSOR_COLS = list(SENSOR_RANGES.keys())


def _to_quarantine_records(
    df: pd.DataFrame, table_name: str, reason_code: str, detail: str
) -> pd.DataFrame:
    """Convert rejected rows into standardized quarantine records."""
    if df.empty:
        return pd.DataFrame(
            columns=["source_table", "record_id", "reason_code", "detail", "raw_payload"]
        )
    records = []
    for _, row in df.iterrows():
        payload = {k: (None if pd.isna(v) else str(v)) for k, v in row.items()}
        records.append(
            {
                "source_table": table_name,
                "record_id": str(row.get("batch_id", "")),
                "reason_code": reason_code,
                "detail": detail,
                "raw_payload": json.dumps(payload),
            }
        )
    return pd.DataFrame(records)


def validate_batches(
    df_batches: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """Validate batch_id format (BATCH-YYYYMMDD-NNN) and uniqueness."""
    df = df_batches.copy()
    total = len(df)

    # 1. Regex format check
    format_valid = df["batch_id"].astype(str).str.match(BATCH_ID_PATTERN)
    bad_format = df[~format_valid]
    q_format = _to_quarantine_records(
        bad_format,
        "batches",
        "INVALID_BATCH_ID_FORMAT",
        "batch_id does not match ^BATCH-YYYYMMDD-NNN$",
    )
    df_fmt_ok = df[format_valid].copy()

    # 2. Uniqueness check (keep first occurrence, quarantine duplicates)
    dup_mask = df_fmt_ok.duplicated(subset=["batch_id"], keep="first")
    bad_dup = df_fmt_ok[dup_mask]
    q_dup = _to_quarantine_records(
        bad_dup,
        "batches",
        "DUPLICATE_BATCH_ID",
        "Duplicate batch_id found in batches",
    )
    clean_df = df_fmt_ok[~dup_mask].reset_index(drop=True)
    quarantine_df = pd.concat([q_format, q_dup], ignore_index=True)

    summary = {
        "check_name": "Batch ID Format & Uniqueness",
        "records_checked": total,
        "issues_found": len(quarantine_df),
        "quarantined_rows": len(quarantine_df),
        "status": "PASS" if quarantine_df.empty else "WARN",
    }
    return clean_df, quarantine_df, summary


def validate_inspections(
    df_inspections: pd.DataFrame, df_batches_clean: pd.DataFrame
) -> Tuple[pd.DataFrame, pd.DataFrame, List[Dict[str, Any]]]:
    """Normalize inspection labels, validate allowed set and defect_count <= units_produced."""
    df = df_inspections.copy()
    total = len(df)
    quarantine_parts: List[pd.DataFrame] = []

    # Normalize whitespace & case
    df["inspection_label"] = df["inspection_label"].astype(str).str.strip().str.upper()

    # 1. Valid label check
    label_ok = df["inspection_label"].isin(VALID_INSPECTION_LABELS)
    bad_label = df[~label_ok]
    quarantine_parts.append(
        _to_quarantine_records(
            bad_label,
            "inspections",
            "INVALID_INSPECTION_LABEL",
            "inspection_label must be PASS, REWORK, or FAIL",
        )
    )
    df = df[label_ok].copy()

    # 2. Join to clean batches to verify batch exists & defect_count <= units_produced
    units_map = df_batches_clean.set_index("batch_id")["units_produced"].to_dict()
    in_clean_batches = df["batch_id"].isin(units_map)
    bad_orphan = df[~in_clean_batches]
    quarantine_parts.append(
        _to_quarantine_records(
            bad_orphan,
            "inspections",
            "ORPHAN_BATCH_ID",
            "batch_id not present in validated batches",
        )
    )
    df = df[in_clean_batches].copy()

    df["_units"] = df["batch_id"].map(units_map)
    count_ok = (df["defect_count"] >= 0) & (df["defect_count"] <= df["_units"])
    bad_counts = df[~count_ok].drop(columns=["_units"])
    quarantine_parts.append(
        _to_quarantine_records(
            bad_counts,
            "inspections",
            "DEFECTS_EXCEED_UNITS",
            "defect_count must be between 0 and units_produced",
        )
    )
    clean_df = df[count_ok].drop(columns=["_units"]).reset_index(drop=True)
    quarantine_df = pd.concat(quarantine_parts, ignore_index=True)

    summaries = [
        {
            "check_name": "Inspection Labels",
            "records_checked": total,
            "issues_found": len(bad_label),
            "quarantined_rows": len(bad_label),
            "status": "PASS" if bad_label.empty else "WARN",
        },
        {
            "check_name": "Defect Count <= Units Produced",
            "records_checked": total,
            "issues_found": len(bad_counts) + len(bad_orphan),
            "quarantined_rows": len(bad_counts) + len(bad_orphan),
            "status": "PASS" if (bad_counts.empty and bad_orphan.empty) else "WARN",
        },
    ]
    return clean_df, quarantine_df, summaries


def validate_sensors(
    df_sensors: pd.DataFrame,
    df_batches_clean: pd.DataFrame | None = None,
    gap_hours_threshold: float = 1.0,
    null_fraction_threshold: float = 0.10,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, List[Dict[str, Any]]]:
    """Validate sensor value ranges and detect missing sensor periods (>1h gaps & high nulls)."""
    df = df_sensors.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    total = len(df)

    # 1. Range checks per column (NaN values are allowed here and checked in null fraction)
    oor_mask = pd.Series(False, index=df.index)
    for col, (lo, hi) in SENSOR_RANGES.items():
        if col in df.columns:
            col_oor = df[col].notna() & ((df[col] < lo) | (df[col] > hi))
            oor_mask = oor_mask | col_oor

    bad_oor = df[oor_mask]
    quarantine_df = _to_quarantine_records(
        bad_oor,
        "sensor_readings",
        "SENSOR_OUT_OF_RANGE",
        "One or more sensor values outside valid physical range",
    )
    clean_df = df[~oor_mask].reset_index(drop=True)

    # 2. Missing sensor periods: timestamp gaps > 1 hour inside batch window + null fraction
    gap_rows = []
    batch_windows = {}
    if df_batches_clean is not None and not df_batches_clean.empty:
        for _, b in df_batches_clean.iterrows():
            batch_windows[b["batch_id"]] = (
                pd.to_datetime(b["start_time"]),
                pd.to_datetime(b["end_time"]),
            )

    for bid, grp in clean_df.groupby("batch_id"):
        grp_sorted = grp.sort_values("timestamp")
        ts_list = grp_sorted["timestamp"].tolist()
        if bid in batch_windows:
            b_start, b_end = batch_windows[bid]
            ts_list = [b_start] + ts_list + [b_end]

        diffs_h = [
            (ts_list[k + 1] - ts_list[k]).total_seconds() / 3600.0
            for k in range(len(ts_list) - 1)
        ]
        max_gap = max(diffs_h) if diffs_h else 0.0
        gap_count = sum(1 for d in diffs_h if d > gap_hours_threshold)
        null_frac = float(grp_sorted[SENSOR_COLS].isnull().mean().mean())

        has_gap = gap_count > 0
        has_high_null = null_frac > null_fraction_threshold
        if has_gap or has_high_null:
            issue_type = (
                "BOTH"
                if (has_gap and has_high_null)
                else ("TIMESTAMP_GAP" if has_gap else "HIGH_NULL_FRACTION")
            )
            gap_rows.append(
                {
                    "batch_id": bid,
                    "machine_id": str(grp_sorted["machine_id"].iloc[0]),
                    "readings_count": len(grp_sorted),
                    "max_gap_hours": round(max_gap, 2),
                    "gap_count": gap_count,
                    "null_fraction": round(null_frac, 4),
                    "issue_type": issue_type,
                }
            )

    sensor_gaps_df = pd.DataFrame(
        gap_rows,
        columns=[
            "batch_id",
            "machine_id",
            "readings_count",
            "max_gap_hours",
            "gap_count",
            "null_fraction",
            "issue_type",
        ],
    )

    summaries = [
        {
            "check_name": "Sensor Ranges",
            "records_checked": total,
            "issues_found": len(bad_oor),
            "quarantined_rows": len(bad_oor),
            "status": "PASS" if bad_oor.empty else "WARN",
        },
        {
            "check_name": "Missing Sensor Periods (>1h gap or >10% nulls)",
            "records_checked": clean_df["batch_id"].nunique(),
            "issues_found": len(sensor_gaps_df),
            "quarantined_rows": 0,
            "status": "PASS" if sensor_gaps_df.empty else "WARN",
        },
    ]
    return clean_df, quarantine_df, sensor_gaps_df, summaries
