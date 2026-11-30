"""Database connection helpers and PostgreSQL DDL (tables + SQL views)."""

from __future__ import annotations

import time
from typing import Optional

from pymongo import MongoClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

POSTGRES_VIEWS_SQL = [
    """
    CREATE OR REPLACE VIEW v_defect_by_product AS
    SELECT
        b.product,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate,
        qt.acceptable_defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    LEFT JOIN quality_targets qt ON b.product = qt.product
    GROUP BY b.product, qt.acceptable_defect_rate
    ORDER BY defect_rate DESC;
    """,
    """
    CREATE OR REPLACE VIEW v_defect_by_machine AS
    SELECT
        b.machine_id,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    GROUP BY b.machine_id
    ORDER BY defect_rate DESC;
    """,
    """
    CREATE OR REPLACE VIEW v_defect_by_shift AS
    SELECT
        b.shift,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    GROUP BY b.shift
    ORDER BY defect_rate DESC;
    """,
    """
    CREATE OR REPLACE VIEW v_defect_by_lot AS
    SELECT
        b.material_lot,
        ml.supplier,
        ml.material_grade,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    LEFT JOIN material_lots ml ON b.material_lot = ml.lot_id
    GROUP BY b.material_lot, ml.supplier, ml.material_grade
    ORDER BY defect_rate DESC;
    """,
    """
    CREATE OR REPLACE VIEW v_defect_by_week AS
    SELECT
        DATE_TRUNC('week', b.start_time)::date AS week_start,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    GROUP BY DATE_TRUNC('week', b.start_time)::date
    ORDER BY week_start;
    """,
    """
    CREATE OR REPLACE VIEW v_defect_by_machine_shift AS
    SELECT
        b.machine_id,
        b.shift,
        COUNT(DISTINCT b.batch_id) AS n_batches,
        SUM(b.units_produced) AS total_units,
        SUM(i.defect_count) AS total_defects,
        ROUND((SUM(i.defect_count)::numeric / NULLIF(SUM(b.units_produced), 0)), 6) AS defect_rate
    FROM batches b
    JOIN inspections i ON b.batch_id = i.batch_id
    GROUP BY b.machine_id, b.shift
    ORDER BY defect_rate DESC;
    """,
]


def get_postgres_engine(postgres_url: str) -> Engine:
    """Create a resilient SQLAlchemy engine for Neon/Supabase free-tier Postgres."""
    engine = create_engine(
        postgres_url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": 15},
    )
    # One automatic retry in case free-tier DB is waking from sleep
    last_err: Optional[Exception] = None
    for attempt in range(2):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as exc:
            last_err = exc
            if attempt == 0:
                time.sleep(2)
    raise RuntimeError(f"PostgreSQL unreachable after retry: {last_err}")


def get_mongo_client(mongo_uri: str) -> MongoClient:
    """Create a MongoClient with 8s server selection timeout and verify ping."""
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=8000)
    client.admin.command("ping")
    return client


def create_postgres_views(engine: Engine) -> None:
    """Create or replace all reporting SQL views in PostgreSQL."""
    with engine.begin() as conn:
        for ddl in POSTGRES_VIEWS_SQL:
            conn.execute(text(ddl))
