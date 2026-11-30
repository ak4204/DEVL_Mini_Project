"""Synthetic manufacturing data generator with realistic noise and dirty-data injection.

Ports the Colab prototype logic while fixing:
- 15-minute sensor cadence during each batch window (enabling real timestamp-gap detection)
- Noisier planted effects (M03, Night shift, LOT-002, high/low temp, overdue maintenance)
- Intentional dirty data injection (~1% malformed batch_ids, invalid inspection labels,
  out-of-range sensors, duplicate batch rows, multi-hour sensor gaps, defect_count > units)
- Free-text inspection_notes documents for MongoDB
"""

from __future__ import annotations

import datetime
from typing import Dict, Tuple

import numpy as np
import pandas as pd

RANDOM_SEED = 42
N_BATCHES = 500
START_DATE = datetime.date(2024, 1, 1)
END_DATE = datetime.date(2024, 6, 30)

MACHINES = ["M01", "M02", "M03", "M04", "M05"]
SHIFTS = ["Morning", "Afternoon", "Night"]
PRODUCTS = ["ProductA", "ProductB", "ProductC"]
MATERIAL_LOTS = ["LOT-001", "LOT-002", "LOT-003", "LOT-004"]
SUPPLIERS = {
    "LOT-001": "SupplierAlpha",
    "LOT-002": "SupplierBeta",
    "LOT-003": "SupplierAlpha",
    "LOT-004": "SupplierGamma",
}


def generate_batches(
    n: int = N_BATCHES,
    start: datetime.date = START_DATE,
    end: datetime.date = END_DATE,
    rng: np.random.Generator | None = None,
) -> pd.DataFrame:
    """Generate clean production batch records."""
    rng = rng or np.random.default_rng(RANDOM_SEED)
    date_range = (end - start).days
    batch_dates = sorted(
        start + datetime.timedelta(days=int(d))
        for d in rng.integers(0, date_range + 1, size=n)
    )

    date_counts: Dict[str, int] = {}
    batch_ids = []
    for d in batch_dates:
        key = d.strftime("%Y%m%d")
        date_counts[key] = date_counts.get(key, 0) + 1
        batch_ids.append(f"BATCH-{key}-{date_counts[key]:03d}")

    shift_hours = {"Morning": 6, "Afternoon": 14, "Night": 22}
    shifts_assigned = rng.choice(SHIFTS, size=n)
    start_times = [
        datetime.datetime.combine(
            batch_dates[i], datetime.time(shift_hours[str(shifts_assigned[i])], 0)
        )
        for i in range(n)
    ]
    durations = rng.integers(4, 11, size=n)
    end_times = [
        start_times[i] + datetime.timedelta(hours=int(durations[i]))
        for i in range(n)
    ]

    return pd.DataFrame(
        {
            "batch_id": batch_ids,
            "product": rng.choice(PRODUCTS, size=n),
            "machine_id": rng.choice(MACHINES, size=n),
            "shift": shifts_assigned,
            "material_lot": rng.choice(MATERIAL_LOTS, size=n),
            "start_time": start_times,
            "end_time": end_times,
            "units_produced": rng.integers(80, 300, size=n),
        }
    )


def generate_maintenance(
    machines: list[str] = MACHINES,
    start: datetime.date = START_DATE,
    end: datetime.date = END_DATE,
    rng: np.random.Generator | None = None,
) -> pd.DataFrame:
    """Generate scheduled (~21d) and unscheduled maintenance events per machine."""
    rng = rng or np.random.default_rng(RANDOM_SEED)
    records = []
    tech_pool = [f"TECH-{i:02d}" for i in range(1, 9)]

    for machine in machines:
        current = start + datetime.timedelta(days=int(rng.integers(3, 14)))
        while current <= end:
            records.append(
                {
                    "machine_id": machine,
                    "maintenance_date": datetime.datetime.combine(
                        current, datetime.time(int(rng.integers(0, 24)), 0)
                    ),
                    "maintenance_type": "Scheduled",
                    "duration_hours": round(float(rng.uniform(2, 8)), 1),
                    "technician_id": str(rng.choice(tech_pool)),
                }
            )
            current += datetime.timedelta(days=int(rng.integers(18, 32)))

        for _ in range(int(rng.integers(2, 5))):
            udate = start + datetime.timedelta(
                days=int(rng.integers(5, (end - start).days))
            )
            records.append(
                {
                    "machine_id": machine,
                    "maintenance_date": datetime.datetime.combine(
                        udate, datetime.time(int(rng.integers(0, 24)), 0)
                    ),
                    "maintenance_type": "Unscheduled",
                    "duration_hours": round(float(rng.uniform(1, 12)), 1),
                    "technician_id": str(rng.choice(tech_pool)),
                }
            )

    return (
        pd.DataFrame(records)
        .sort_values(["machine_id", "maintenance_date"])
        .reset_index(drop=True)
    )


def _prior_maintenance_days(df_b: pd.DataFrame, df_m: pd.DataFrame) -> pd.Series:
    """Compute days since last maintenance strictly before batch start_time (NaN if none)."""
    m_dt = pd.to_datetime(df_m["maintenance_date"])
    df_m_local = df_m.assign(_dt=m_dt)
    days = []
    for _, row in df_b.iterrows():
        bstart = pd.to_datetime(row["start_time"])
        prior = df_m_local[
            (df_m_local["machine_id"] == row["machine_id"])
            & (df_m_local["_dt"] < bstart)
        ]
        if prior.empty:
            days.append(np.nan)
        else:
            last_dt = prior["_dt"].max()
            days.append((bstart - last_dt).total_seconds() / 86400.0)
    return pd.Series(days, index=df_b.index)


def generate_sensors(
    df_b: pd.DataFrame,
    null_rate: float = 0.05,
    rng: np.random.Generator | None = None,
) -> pd.DataFrame:
    """Generate ~15-minute cadence sensor readings during each batch window."""
    rng = rng or np.random.default_rng(RANDOM_SEED)
    records = []

    for _, row in df_b.iterrows():
        start_ts = pd.to_datetime(row["start_time"]).to_pydatetime()
        end_ts = pd.to_datetime(row["end_time"]).to_pydatetime()
        # Base batch-level drift for realism
        batch_temp_offset = float(rng.normal(0, 8))
        batch_vib_offset = float(rng.normal(0, 1.5))

        ts = start_ts
        while ts <= end_ts:
            temp = rng.uniform(68, 108) + batch_temp_offset
            press = rng.uniform(2.0, 9.5) + rng.normal(0, 0.4)
            vib = rng.uniform(1.5, 11.5) + batch_vib_offset
            humid = rng.uniform(32, 78) + rng.normal(0, 3.0)

            if row["machine_id"] == "M03":
                temp += rng.uniform(4, 12)
                vib += rng.uniform(1.5, 4.5)
            if row["shift"] == "Night":
                temp += rng.uniform(-7, 9)

            records.append(
                {
                    "batch_id": row["batch_id"],
                    "machine_id": row["machine_id"],
                    "timestamp": ts,
                    "temperature_C": round(float(np.clip(temp, 52, 128)), 2),
                    "pressure_bar": round(float(np.clip(press, 0.7, 11.5)), 2),
                    "vibration_mm_s": round(float(np.clip(vib, 0.2, 19.2)), 2),
                    "humidity_pct": round(float(np.clip(humid, 22, 88)), 2),
                }
            )
            ts += datetime.timedelta(minutes=15)

    df = pd.DataFrame(records)
    sensor_cols = ["temperature_C", "pressure_bar", "vibration_mm_s", "humidity_pct"]
    null_mask = rng.random(df[sensor_cols].shape) < null_rate
    df[sensor_cols] = df[sensor_cols].mask(null_mask)
    return df


def generate_inspections_and_notes(
    df_b: pd.DataFrame,
    df_s: pd.DataFrame,
    df_m: pd.DataFrame,
    rng: np.random.Generator | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Generate inspection outcomes and free-text notes with noisy planted effects."""
    rng = rng or np.random.default_rng(RANDOM_SEED)
    inspector_pool = [f"INS-{i:02d}" for i in range(1, 7)]

    batch_means = (
        df_s.groupby("batch_id")[["temperature_C", "vibration_mm_s"]]
        .mean()
        .rename(columns=lambda c: f"mean_{c}")
    )
    maint_days = _prior_maintenance_days(df_b, df_m)
    work = df_b.join(batch_means, on="batch_id").assign(_maint_days=maint_days)

    insp_records = []
    note_records = []

    for _, row in work.iterrows():
        # Base defect probability + batch-level random noise for realistic variance
        p = 0.042 + float(rng.normal(0, 0.012))

        if row["machine_id"] == "M03":
            p += 0.032 + float(rng.normal(0, 0.008))
        if row["shift"] == "Night":
            p += 0.018 + float(rng.normal(0, 0.006))
        if row["material_lot"] == "LOT-002":
            p += 0.025 + float(rng.normal(0, 0.007))

        mean_temp = row.get("mean_temperature_C")
        if pd.notna(mean_temp) and (mean_temp > 100 or mean_temp < 70):
            p += 0.018

        mdays = row.get("_maint_days")
        if pd.notna(mdays) and mdays > 30:
            p += 0.020

        p = float(np.clip(p, 0.005, 0.45))
        n_units = int(row["units_produced"])
        defects = int(rng.binomial(n_units, p))
        rate = defects / n_units if n_units > 0 else 0.0

        if rate < 0.035:
            label = "PASS"
        elif rate < 0.095:
            label = "REWORK"
        else:
            label = "FAIL"

        insp_id = str(rng.choice(inspector_pool))
        insp_records.append(
            {
                "batch_id": row["batch_id"],
                "inspection_label": label,
                "defect_count": defects,
                "inspector_id": insp_id,
            }
        )

        # Free-text inspection note for MongoDB
        note_parts = [f"Batch {row['batch_id']} on {row['machine_id']} ({row['shift']} shift)."]
        if pd.notna(mean_temp) and mean_temp > 100:
            note_parts.append(f"Elevated mean temperature observed ({mean_temp:.1f} C).")
        elif pd.notna(mean_temp) and mean_temp < 70:
            note_parts.append(f"Low operating temperature observed ({mean_temp:.1f} C).")
        mean_vib = row.get("mean_vibration_mm_s")
        if pd.notna(mean_vib) and mean_vib > 10:
            note_parts.append(f"Higher vibration levels noted ({mean_vib:.1f} mm/s).")
        if row["material_lot"] == "LOT-002":
            note_parts.append("Material from LOT-002 (SupplierBeta, grade C).")
        if label == "FAIL":
            note_parts.append(f"High defect count ({defects}/{n_units}); escalated for review.")
        elif label == "REWORK":
            note_parts.append(f"Moderate defects ({defects}/{n_units}); routed to rework.")
        else:
            note_parts.append("Within normal tolerance.")

        note_records.append(
            {
                "batch_id": row["batch_id"],
                "machine_id": row["machine_id"],
                "inspector_id": insp_id,
                "timestamp": pd.to_datetime(row["end_time"]).to_pydatetime(),
                "inspection_label": label,
                "note": " ".join(note_parts),
            }
        )

    return pd.DataFrame(insp_records), pd.DataFrame(note_records)


def inject_dirty_data(
    df_batches: pd.DataFrame,
    df_sensors: pd.DataFrame,
    df_inspections: pd.DataFrame,
    rng: np.random.Generator | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Inject realistic data-quality defects for ETL validation & quarantine."""
    rng = rng or np.random.default_rng(RANDOM_SEED + 99)
    b = df_batches.copy()
    s = df_sensors.copy()
    i = df_inspections.copy()

    # 1. ~1% malformed batch_ids (5 rows)
    malformed_ids = [
        "BAD-20240105-1",
        "BATCH-240110-002",
        "INVALID_ID",
        "BATCH-20240201",
        "BATCH-20240315-AB",
    ]
    bad_idx = rng.choice(b.index, size=len(malformed_ids), replace=False)
    for idx, bad_id in zip(bad_idx, malformed_ids):
        old_id = b.at[idx, "batch_id"]
        b.at[idx, "batch_id"] = bad_id
        i.loc[i["batch_id"] == old_id, "batch_id"] = bad_id
        s.loc[s["batch_id"] == old_id, "batch_id"] = bad_id

    # 2. Duplicate batch rows (4 rows)
    dup_rows = b.iloc[[10, 45, 120, 250]].copy()
    b = pd.concat([b, dup_rows], ignore_index=True)

    # 3. Invalid & unnormalized inspection labels
    clean_insp_idx = i.index[~i["batch_id"].isin(malformed_ids)].tolist()
    chosen = rng.choice(clean_insp_idx, size=8, replace=False)
    # 4 invalid labels -> quarantined
    i.at[chosen[0], "inspection_label"] = "pas"
    i.at[chosen[1], "inspection_label"] = "Failed"
    i.at[chosen[2], "inspection_label"] = "UNKNOWN"
    i.at[chosen[3], "inspection_label"] = "pass?"
    # 4 normalizable labels -> cleaned to PASS/REWORK/FAIL
    i.at[chosen[4], "inspection_label"] = " pass "
    i.at[chosen[5], "inspection_label"] = "rework"
    i.at[chosen[6], "inspection_label"] = "Fail "
    i.at[chosen[7], "inspection_label"] = "PASS "

    # 4. defect_count > units_produced on 2 rows
    over_idx = rng.choice(clean_insp_idx[10:50], size=2, replace=False)
    for idx in over_idx:
        bid = i.at[idx, "batch_id"]
        units = int(b.loc[b["batch_id"] == bid, "units_produced"].iloc[0])
        i.at[idx, "defect_count"] = units + 15

    # 5. Out-of-range sensor readings (~25 readings)
    oor_idx = rng.choice(s.index, size=25, replace=False)
    for k, idx in enumerate(oor_idx):
        mod = k % 4
        if mod == 0:
            s.at[idx, "temperature_C"] = float(rng.choice([185.4, 14.2, 210.0]))
        elif mod == 1:
            s.at[idx, "pressure_bar"] = float(rng.choice([-1.2, 24.5, 0.0]))
        elif mod == 2:
            s.at[idx, "vibration_mm_s"] = float(rng.choice([42.7, -2.0, 58.1]))
        else:
            s.at[idx, "humidity_pct"] = float(rng.choice([105.0, 3.5, 118.2]))

    # 6. Multi-hour sensor gaps (>1 hr) in 3 batches
    gap_batches = b["batch_id"].iloc[[30, 140, 310]].tolist()
    drop_indices = []
    for bid in gap_batches:
        sub = s[s["batch_id"] == bid].sort_values("timestamp")
        if len(sub) > 12:
            # Drop 10 consecutive readings (2.5 hours gap) in the middle
            mid = len(sub) // 2
            drop_indices.extend(sub.index[mid - 4 : mid + 6].tolist())
    s = s.drop(index=drop_indices).reset_index(drop=True)

    # 7. High null fraction (>15%) in 2 batches
    high_null_batches = b["batch_id"].iloc[[65, 220]].tolist()
    sensor_cols = ["temperature_C", "pressure_bar", "vibration_mm_s", "humidity_pct"]
    for bid in high_null_batches:
        mask = s["batch_id"] == bid
        sub_idx = s.index[mask]
        null_pick = rng.choice(sub_idx, size=max(1, int(len(sub_idx) * 0.45)), replace=False)
        s.loc[null_pick, sensor_cols] = np.nan

    return b, s, i


def generate_all(seed: int = RANDOM_SEED) -> Dict[str, pd.DataFrame]:
    """Generate all 6 manufacturing tables plus inspection notes."""
    rng = np.random.default_rng(seed)

    df_batches = generate_batches(N_BATCHES, START_DATE, END_DATE, rng=rng)
    df_maintenance = generate_maintenance(MACHINES, START_DATE, END_DATE, rng=rng)
    df_sensors = generate_sensors(df_batches, null_rate=0.05, rng=rng)
    df_inspections, df_notes = generate_inspections_and_notes(
        df_batches, df_sensors, df_maintenance, rng=rng
    )

    df_batches, df_sensors, df_inspections = inject_dirty_data(
        df_batches, df_sensors, df_inspections, rng=rng
    )

    df_materials = pd.DataFrame(
        {
            "lot_id": MATERIAL_LOTS,
            "supplier": [SUPPLIERS[l] for l in MATERIAL_LOTS],
            "material_grade": ["A", "C", "B", "B"],
            "moisture_pct": [2.1, 5.8, 3.4, 3.0],
            "hardness_score": [82, 61, 76, 79],
        }
    )

    df_quality_targets = pd.DataFrame(
        {
            "product": PRODUCTS,
            "acceptable_defect_rate": [0.03, 0.05, 0.04],
        }
    )

    return {
        "batches": df_batches,
        "maintenance_events": df_maintenance,
        "material_lots": df_materials,
        "quality_targets": df_quality_targets,
        "sensor_readings": df_sensors,
        "inspections": df_inspections,
        "inspection_notes": df_notes,
    }
