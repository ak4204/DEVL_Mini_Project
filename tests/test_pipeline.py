"""Unit tests for validators, weighted defect rate, maintenance/rolling features, associations, and SQL guard."""

from __future__ import annotations

import datetime
import numpy as np
import pandas as pd

from analysis.associations import CAVEAT_TEXT, rank_associations
from etl.features import (
    compute_maintenance_features,
    compute_rolling_sensor_features,
    compute_weighted_defect_rate,
)
from etl.validate import validate_batches, validate_inspections, validate_sensors
from utils.data_access import validate_readonly_sql


def test_validate_batches_format_and_uniqueness() -> None:
    df = pd.DataFrame(
        {
            "batch_id": ["BATCH-20240101-001", "BATCH-20240101-001", "BAD-123"],
            "units_produced": [100, 100, 120],
        }
    )
    clean, q, summary = validate_batches(df)
    assert len(clean) == 1
    assert clean.iloc[0]["batch_id"] == "BATCH-20240101-001"
    assert set(q["reason_code"]) == {"DUPLICATE_BATCH_ID", "INVALID_BATCH_ID_FORMAT"}
    assert summary["quarantined_rows"] == 2


def test_validate_inspections_normalization_and_bounds() -> None:
    batches = pd.DataFrame({"batch_id": ["BATCH-20240101-001", "BATCH-20240101-002"], "units_produced": [100, 50]})
    insp = pd.DataFrame(
        {
            "batch_id": ["BATCH-20240101-001", "BATCH-20240101-002", "BATCH-20240101-001", "BATCH-20240101-002"],
            "inspection_label": [" pass ", "pas", "Failed", "REWORK"],
            "defect_count": [2, 1, 1, 60],  # 60 > 50 should be quarantined
        }
    )
    clean, q, _ = validate_inspections(insp, batches)
    assert len(clean) == 1
    assert clean.iloc[0]["inspection_label"] == "PASS"
    assert set(q["reason_code"]) == {"INVALID_INSPECTION_LABEL", "DEFECTS_EXCEED_UNITS"}


def test_validate_sensors_ranges_and_gaps() -> None:
    batches = pd.DataFrame(
        {
            "batch_id": ["BATCH-20240101-001"],
            "start_time": [datetime.datetime(2024, 1, 1, 6, 0)],
            "end_time": [datetime.datetime(2024, 1, 1, 12, 0)],
        }
    )
    sensors = pd.DataFrame(
        {
            "batch_id": ["BATCH-20240101-001"] * 3,
            "machine_id": ["M01"] * 3,
            "timestamp": [
                datetime.datetime(2024, 1, 1, 6, 0),
                datetime.datetime(2024, 1, 1, 9, 30),  # 3.5h gap > 1h
                datetime.datetime(2024, 1, 1, 10, 0),
            ],
            "temperature_C": [80.0, 210.0, 82.0],  # 210.0 is out of range
            "pressure_bar": [5.0, 5.0, 5.0],
            "vibration_mm_s": [4.0, 4.0, 4.0],
            "humidity_pct": [50.0, 50.0, 50.0],
        }
    )
    clean, q, gaps, _ = validate_sensors(sensors, batches)
    assert len(clean) == 2
    assert len(q) == 1
    assert q.iloc[0]["reason_code"] == "SENSOR_OUT_OF_RANGE"
    assert len(gaps) == 1
    assert gaps.iloc[0]["issue_type"] == "TIMESTAMP_GAP"


def test_weighted_defect_rate_hand_checked() -> None:
    # Batch 1: 10 defects / 1000 units (1%)
    # Batch 2: 10 defects / 100 units (10%)
    # Unweighted mean = 5.5%, Weighted = 20 / 1100 = 0.01818...
    df = pd.DataFrame(
        {
            "batch_id": ["B1", "B2"],
            "machine_id": ["M01", "M01"],
            "units_produced": [1000, 100],
            "defect_count": [10, 10],
        }
    )
    res = compute_weighted_defect_rate(df, "machine_id")
    assert res.iloc[0]["total_defects"] == 20
    assert res.iloc[0]["total_units"] == 1100
    assert res.iloc[0]["n_batches"] == 2
    assert np.isclose(res.iloc[0]["defect_rate"], 20 / 1100)


def test_maintenance_features_no_leakage_and_nan() -> None:
    batches = pd.DataFrame(
        {
            "batch_id": ["B1", "B2"],
            "machine_id": ["M01", "M02"],
            "start_time": [
                datetime.datetime(2024, 1, 10, 6, 0),
                datetime.datetime(2024, 1, 10, 6, 0),
            ],
        }
    )
    maint = pd.DataFrame(
        {
            "machine_id": ["M01", "M01", "M02"],
            "maintenance_date": [
                datetime.datetime(2024, 1, 5, 6, 0),   # 5 days before B1
                datetime.datetime(2024, 1, 15, 6, 0),  # future leakage - must ignore
                datetime.datetime(2024, 1, 12, 6, 0),  # after M02 B2 start - must ignore
            ],
        }
    )
    res = compute_maintenance_features(batches, maint)
    r1 = res[res["batch_id"] == "B1"].iloc[0]
    r2 = res[res["batch_id"] == "B2"].iloc[0]

    assert np.isclose(r1["time_since_last_maintenance"], 5.0)
    assert bool(r1["never_maintained"]) is False
    assert r1["maintenance_band"] == "0-7"

    assert pd.isna(r2["time_since_last_maintenance"])
    assert bool(r2["never_maintained"]) is True
    assert r2["maintenance_band"] == "Never"


def test_rolling_sensor_features_no_leakage() -> None:
    batches = pd.DataFrame(
        {
            "batch_id": ["B1"],
            "machine_id": ["M01"],
            "end_time": [datetime.datetime(2024, 1, 2, 12, 0)],
        }
    )
    sensors = pd.DataFrame(
        {
            "batch_id": ["B1", "B1", "B2"],
            "machine_id": ["M01", "M01", "M01"],
            "timestamp": [
                datetime.datetime(2024, 1, 2, 10, 0),  # before end_time
                datetime.datetime(2024, 1, 2, 11, 0),  # before end_time
                datetime.datetime(2024, 1, 2, 14, 0),  # AFTER end_time -> must NOT leak
            ],
            "temperature_C": [70.0, 90.0, 999.0],
            "vibration_mm_s": [2.0, 4.0, 999.0],
            "pressure_bar": [5.0, 5.0, 999.0],
        }
    )
    res = compute_rolling_sensor_features(batches, sensors)
    assert np.isclose(res.iloc[0]["rolling_24h_mean_temp"], 80.0)
    assert np.isclose(res.iloc[0]["rolling_7d_mean_temp"], 80.0)


def test_rank_associations_hand_checked() -> None:
    # M03: 100/1000 defects (10%), M01: 10/1000 defects (1%), M02: 5/200 (dropped by min_units=500)
    df = pd.DataFrame(
        {
            "batch_id": ["B1", "B2", "B3", "B4", "B5"],
            "machine_id": ["M03", "M03", "M01", "M01", "M02"],
            "shift": ["Night", "Night", "Morning", "Morning", "Morning"],
            "material_lot": ["LOT-002", "LOT-002", "LOT-001", "LOT-001", "LOT-001"],
            "product": ["ProductA", "ProductA", "ProductB", "ProductB", "ProductB"],
            "maintenance_band": ["31+", "31+", "0-7", "0-7", "0-7"],
            "temp_band": ["High (>100C)", "High (>100C)", "Normal (70-100C)", "Normal (70-100C)", "Normal (70-100C)"],
            "vibration_spike": [1, 1, 0, 0, 0],
            "avg_temperature_C": [105.0, 106.0, 80.0, 82.0, 81.0],
            "time_since_last_maintenance": [40.0, 42.0, 3.0, 4.0, 5.0],
            "units_produced": [500, 500, 500, 500, 200],
            "defect_count": [50, 50, 5, 5, 5],
        }
    )
    res = rank_associations(df, factors=["machine_id"], min_units=500)
    assert set(res["level"]) == {"M03", "M01"}  # M02 dropped (<500 units)
    m03 = res[res["level"] == "M03"].iloc[0]
    assert m03["rate"] == 0.1
    assert m03["rate_ratio"] > 5.0
    assert m03["adj_p"] < 0.001
    assert m03["caveat"] == CAVEAT_TEXT


def test_validate_readonly_sql() -> None:
    assert validate_readonly_sql("SELECT * FROM batch_analysis LIMIT 10")[0] is True
    assert validate_readonly_sql("DROP TABLE batches")[0] is False
    assert validate_readonly_sql("SELECT 1; DELETE FROM batches")[0] is False
    assert validate_readonly_sql("INSERT INTO batches VALUES (1)")[0] is False
