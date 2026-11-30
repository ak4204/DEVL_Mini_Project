"""Main ETL pipeline runner: python -m etl.run [--demo-only].

Extracts synthetic manufacturing data (and stages raw sensor_readings &
inspection_notes in MongoDB Atlas), validates & quarantines bad rows,
engineers leakage-free features, runs association ranking + evidence export,
loads PostgreSQL tables & views, logs the ETL run, and exports data/demo/
snapshots for offline Demo Mode.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Dict

import pandas as pd
from sqlalchemy import text

from analysis.associations import rank_associations
from config import PROJECT_ROOT, load_config
from data.generate import generate_all
from etl.db import create_postgres_views, get_mongo_client, get_postgres_engine
from etl.features import build_batch_analysis
from etl.validate import validate_batches, validate_inspections, validate_sensors

DEMO_DIR = PROJECT_ROOT / "data" / "demo"
EVIDENCE_DIR = PROJECT_ROOT / "evidence"


def _export_demo_snapshots(
    tables: Dict[str, pd.DataFrame],
    notes_df: pd.DataFrame,
    sensors_clean: pd.DataFrame,
) -> None:
    """Export compact CSV + SQLite + JSON snapshots to data/demo/ for Demo Mode."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    sqlite_path = DEMO_DIR / "demo.sqlite"

    with sqlite3.connect(sqlite_path) as conn:
        for name, df in tables.items():
            df_export = df.copy()
            for col in df_export.columns:
                if pd.api.types.is_datetime64_any_dtype(df_export[col]):
                    df_export[col] = df_export[col].dt.strftime("%Y-%m-%d %H:%M:%S")
            df_export.to_csv(DEMO_DIR / f"{name}.csv", index=False)
            df_export.to_sql(name, conn, if_exists="replace", index=False)

    # Save compact Mongo sample docs & sensor summary for Demo Mode
    sample_sensors = sensors_clean.head(50).copy()
    sample_sensors["timestamp"] = sample_sensors["timestamp"].astype(str)
    sample_sensors.to_json(
        DEMO_DIR / "mongo_sensor_sample.json", orient="records", indent=2
    )

    sample_notes = notes_df.head(50).copy()
    sample_notes["timestamp"] = sample_notes["timestamp"].astype(str)
    sample_notes.to_json(
        DEMO_DIR / "mongo_notes_sample.json", orient="records", indent=2
    )

    meta = {
        "sensor_readings_count": int(len(sensors_clean)),
        "inspection_notes_count": int(len(notes_df)),
        "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    (DEMO_DIR / "mongo_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def run_pipeline(demo_only: bool = False) -> Dict[str, int]:
    """Execute the full ETL pipeline."""
    t0 = time.perf_counter()
    started_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    run_id = f"RUN-{started_at.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    cfg = load_config()

    print(f"[ETL] Starting run {run_id} (demo_only={demo_only})")

    # 1. Extract / Generate
    raw = generate_all()
    df_batches_raw = raw["batches"]
    df_maintenance = raw["maintenance_events"]
    df_materials = raw["material_lots"]
    df_targets = raw["quality_targets"]
    df_sensors_raw = raw["sensor_readings"]
    df_inspections_raw = raw["inspections"]
    df_notes_raw = raw["inspection_notes"]

    rows_in = (
        len(df_batches_raw) + len(df_inspections_raw) + len(df_sensors_raw)
    )

    # Load raw sensor_readings & inspection_notes to MongoDB if configured
    if not demo_only and cfg.has_mongo:
        try:
            mclient = get_mongo_client(cfg.mongo_uri)
            mdb = mclient[cfg.mongo_db]
            mdb["sensor_readings"].delete_many({})
            mdb["inspection_notes"].delete_many({})
            # Insert in chunks to stay friendly with Atlas M0
            sensor_docs = df_sensors_raw.to_dict("records")
            for i in range(0, len(sensor_docs), 2000):
                mdb["sensor_readings"].insert_many(sensor_docs[i : i + 2000])
            mdb["inspection_notes"].insert_many(df_notes_raw.to_dict("records"))
            print(
                f"[ETL] MongoDB loaded: {len(sensor_docs)} sensor_readings, "
                f"{len(df_notes_raw)} inspection_notes"
            )
            mclient.close()
        except Exception as exc:
            print(f"[ETL] Warning: MongoDB load skipped ({exc})")

    # 2. Validate & Quarantine
    batches_clean, q_batches, sum_batches = validate_batches(df_batches_raw)
    inspections_clean, q_insp, sum_insp_list = validate_inspections(
        df_inspections_raw, batches_clean
    )
    sensors_clean, q_sensors, sensor_gaps_df, sum_sens_list = validate_sensors(
        df_sensors_raw, batches_clean
    )

    quarantine_df = pd.concat([q_batches, q_insp, q_sensors], ignore_index=True)
    quarantine_df["run_id"] = run_id
    quarantine_df["quarantined_at"] = started_at

    validation_summary_df = pd.DataFrame(
        [sum_batches] + sum_insp_list + sum_sens_list
    )
    validation_summary_df["run_id"] = run_id

    # 3. Feature Engineering
    batch_analysis_df = build_batch_analysis(
        df_batches=batches_clean,
        df_inspections=inspections_clean,
        df_materials=df_materials,
        df_maintenance=df_maintenance,
        df_sensors=sensors_clean,
        df_quality_targets=df_targets,
    )

    # 4. Association Ranking & Evidence CSVs
    associations_df = rank_associations(
        batch_analysis_df, min_units=500, evidence_dir=EVIDENCE_DIR
    )

    duration_sec = round(time.perf_counter() - t0, 2)
    rows_out = len(batches_clean) + len(inspections_clean) + len(sensors_clean)
    rows_rejected = len(quarantine_df)

    run_log_df = pd.DataFrame(
        [
            {
                "run_id": run_id,
                "started_at": started_at,
                "finished_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
                "duration_sec": duration_sec,
                "rows_in": rows_in,
                "rows_out": rows_out,
                "rows_rejected": rows_rejected,
                "batches_clean": len(batches_clean),
                "sensor_gaps_flagged": len(sensor_gaps_df),
                "status": "SUCCESS",
            }
        ]
    )

    pg_tables = {
        "batches": batches_clean,
        "maintenance_events": df_maintenance,
        "material_lots": df_materials,
        "inspections": inspections_clean,
        "quality_targets": df_targets,
        "batch_analysis": batch_analysis_df,
        "quarantine": quarantine_df,
        "sensor_gaps": sensor_gaps_df,
        "validation_summary": validation_summary_df,
        "associations_ranked": associations_df,
        "etl_run_log": run_log_df,
    }

    # 5. Load into PostgreSQL if configured
    if not demo_only and cfg.has_postgres:
        try:
            engine = get_postgres_engine(cfg.postgres_url)
            with engine.begin() as conn:
                for view_name in [
                    "v_defect_by_product",
                    "v_defect_by_machine",
                    "v_defect_by_shift",
                    "v_defect_by_lot",
                    "v_defect_by_week",
                    "v_defect_by_machine_shift",
                ]:
                    conn.execute(text(f"DROP VIEW IF EXISTS {view_name} CASCADE"))

            for name, df in pg_tables.items():
                if name == "etl_run_log":
                    df.to_sql(name, engine, if_exists="append", index=False)
                else:
                    df.to_sql(name, engine, if_exists="replace", index=False)

            create_postgres_views(engine)
            print("[ETL] PostgreSQL tables and views loaded successfully.")
        except Exception as exc:
            print(f"[ETL] Warning: PostgreSQL load skipped ({exc})")

    # 6. Export Demo Mode snapshots (always keep up-to-date)
    _export_demo_snapshots(pg_tables, df_notes_raw, sensors_clean)
    print(
        f"[ETL] Done in {duration_sec:.2f}s | "
        f"batches={len(batches_clean)} | rejected={rows_rejected} | "
        f"patterns={len(associations_df)}"
    )
    return {
        "rows_in": rows_in,
        "rows_out": rows_out,
        "rows_rejected": rows_rejected,
        "batches_clean": len(batches_clean),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Manufacturing QC ETL pipeline.")
    parser.add_argument(
        "--demo-only",
        action="store_true",
        help="Skip remote DB writes and only generate local data/demo snapshots & evidence.",
    )
    args = parser.parse_args()
    run_pipeline(demo_only=args.demo_only)


if __name__ == "__main__":
    main()
