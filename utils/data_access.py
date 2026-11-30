"""Read-only data access layer with caching, free-tier DB resilience, and Demo Mode fallback."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st
from pymongo import MongoClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from config import PROJECT_ROOT, load_config

DEMO_DIR = PROJECT_ROOT / "data" / "demo"

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|EXECUTE|CALL|ATTACH|DETACH|PRAGMA)\b",
    re.IGNORECASE,
)


@st.cache_resource(show_spinner=False)
def get_cached_postgres_engine(postgres_url: str) -> Tuple[Optional[Engine], Optional[str]]:
    """Create and cache a SQLAlchemy engine with pool_pre_ping and 1 retry."""
    if not postgres_url or "<" in postgres_url:
        return None, "POSTGRES_URL not configured"

    engine = create_engine(
        postgres_url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": 15},
    )
    last_err: Optional[Exception] = None
    for attempt in range(2):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine, None
        except Exception as exc:
            last_err = exc
            if attempt == 0:
                time.sleep(1.5)
    return None, str(last_err)


@st.cache_resource(show_spinner=False)
def get_cached_mongo_client(mongo_uri: str) -> Tuple[Optional[MongoClient], Optional[str]]:
    """Create and cache a MongoClient with 8s serverSelectionTimeoutMS."""
    if not mongo_uri or "<" in mongo_uri:
        return None, "MONGO_URI not configured"
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=8000)
        client.admin.command("ping")
        return client, None
    except Exception as exc:
        return None, str(exc)


def get_health_status() -> Dict[str, Any]:
    """Return live health status for Postgres, Mongo, and overall mode."""
    cfg = load_config()
    pg_engine, pg_err = get_cached_postgres_engine(cfg.postgres_url)
    mg_client, mg_err = get_cached_mongo_client(cfg.mongo_uri)

    pg_ok = pg_engine is not None
    mg_ok = mg_client is not None
    # If PostgreSQL (our core relational warehouse) is OK, we are live!
    mode = "live" if pg_ok else "demo"
    return {
        "postgres_ok": pg_ok,
        "postgres_status": "OK" if pg_ok else f"FAIL ({pg_err or 'unavailable'})",
        "mongo_ok": mg_ok,
        "mongo_status": "OK" if mg_ok else f"FAIL ({mg_err or 'unavailable'})",
        "mode": mode,
        "mongo_db": cfg.mongo_db,
    }


def render_demo_banner() -> Dict[str, Any]:
    """Render a visible Demo Mode banner if live DBs are unreachable."""
    health = get_health_status()
    if health["mode"] == "demo":
        st.warning(
            "**Demo mode — live database unreachable.** "
            "Displaying local snapshot from `data/demo/`.",
            icon="⚠️",
        )
    return health


@st.cache_data(ttl=600, show_spinner=False)
def load_table(table_name: str) -> pd.DataFrame:
    """Load a table from PostgreSQL (live) or data/demo/<table_name>.csv (demo)."""
    cfg = load_config()
    engine, _ = get_cached_postgres_engine(cfg.postgres_url)
    if engine is not None:
        try:
            with engine.connect() as conn:
                df = pd.read_sql_query(text(f"SELECT * FROM {table_name}"), conn)
            return df
        except Exception:
            pass

    csv_path = DEMO_DIR / f"{table_name}.csv"
    if csv_path.exists():
        return pd.read_csv(csv_path)
    return pd.DataFrame()


@st.cache_data(ttl=600, show_spinner=False)
def get_table_row_counts() -> Dict[str, int]:
    """Return row counts for all Postgres tables (live or demo)."""
    tables = [
        "batches",
        "maintenance_events",
        "material_lots",
        "inspections",
        "quality_targets",
        "batch_analysis",
        "quarantine",
        "sensor_gaps",
        "etl_run_log",
    ]
    cfg = load_config()
    engine, _ = get_cached_postgres_engine(cfg.postgres_url)
    counts: Dict[str, int] = {}
    if engine is not None:
        try:
            with engine.connect() as conn:
                for t in tables:
                    val = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                    counts[t] = int(val or 0)
            return counts
        except Exception:
            pass

    for t in tables:
        p = DEMO_DIR / f"{t}.csv"
        if p.exists():
            counts[t] = int(len(pd.read_csv(p)))
        else:
            counts[t] = 0
    return counts


@st.cache_data(ttl=600, show_spinner=False)
def get_mongo_summary_and_samples() -> Dict[str, Any]:
    """Return Mongo collection counts and sample documents (live or demo)."""
    cfg = load_config()
    client, _ = get_cached_mongo_client(cfg.mongo_uri)
    if client is not None:
        try:
            db = client[cfg.mongo_db]
            sr_count = db["sensor_readings"].count_documents({})
            in_count = db["inspection_notes"].count_documents({})
            sr_docs = list(db["sensor_readings"].find({}, {"_id": 0}).limit(5))
            in_docs = list(db["inspection_notes"].find({}, {"_id": 0}).limit(5))
            return {
                "sensor_readings_count": sr_count,
                "inspection_notes_count": in_count,
                "sensor_samples": sr_docs,
                "note_samples": in_docs,
            }
        except Exception:
            pass

    meta_path = DEMO_DIR / "mongo_meta.json"
    sr_path = DEMO_DIR / "mongo_sensor_sample.json"
    in_path = DEMO_DIR / "mongo_notes_sample.json"

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    sr_docs = json.loads(sr_path.read_text(encoding="utf-8"))[:5] if sr_path.exists() else []
    in_docs = json.loads(in_path.read_text(encoding="utf-8"))[:5] if in_path.exists() else []
    return {
        "sensor_readings_count": meta.get("sensor_readings_count", 0),
        "inspection_notes_count": meta.get("inspection_notes_count", 0),
        "sensor_samples": sr_docs,
        "note_samples": in_docs,
    }


def validate_readonly_sql(sql: str) -> Tuple[bool, str]:
    """Ensure SQL is a single SELECT statement with no write/DDL keywords."""
    cleaned = sql.strip()
    if not cleaned:
        return False, "Query is empty."
    # Strip trailing semicolon
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        return False, "Multiple SQL statements are not allowed."
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return False, "Only SELECT queries are permitted."
    if FORBIDDEN_SQL_PATTERN.search(cleaned):
        return False, "Write, DDL, or administrative SQL keywords are not permitted."
    return True, cleaned


@st.cache_data(ttl=600, show_spinner=False)
def execute_readonly_sql(sql: str) -> Tuple[pd.DataFrame, Optional[str]]:
    """Execute a validated read-only SELECT query with LIMIT 1000 and timeout."""
    ok, msg = validate_readonly_sql(sql)
    if not ok:
        return pd.DataFrame(), msg

    bounded_sql = f"SELECT * FROM ({msg}) AS _sub LIMIT 1000"
    cfg = load_config()
    engine, _ = get_cached_postgres_engine(cfg.postgres_url)

    if engine is not None:
        try:
            with engine.connect() as conn:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                conn.execute(text("SET LOCAL statement_timeout = '5000'"))
                df = pd.read_sql_query(text(bounded_sql), conn)
            return df, None
        except Exception as exc:
            return pd.DataFrame(), f"Query error: {exc}"

    sqlite_path = DEMO_DIR / "demo.sqlite"
    if not sqlite_path.exists():
        return pd.DataFrame(), "Demo SQLite snapshot not found."
    try:
        uri = f"file:{sqlite_path.as_posix()}?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=5.0) as conn:
            df = pd.read_sql_query(bounded_sql, conn)
        return df, None
    except Exception as exc:
        return pd.DataFrame(), f"Demo SQLite query error: {exc}"


def render_sidebar_filters(df: pd.DataFrame) -> pd.DataFrame:
    """Render global sidebar filters and return the filtered batch_analysis DataFrame."""
    if df.empty:
        return df

    work = df.copy()
    work["start_time"] = pd.to_datetime(work["start_time"])

    st.sidebar.header("Filters")
    min_d = work["start_time"].dt.date.min()
    max_d = work["start_time"].dt.date.max()
    date_range = st.sidebar.date_input(
        "Date Range", value=(min_d, max_d), min_value=min_d, max_value=max_d
    )

    products = sorted(work["product"].dropna().unique())
    sel_products = st.sidebar.multiselect("Product", products, default=products)

    machines = sorted(work["machine_id"].dropna().unique())
    sel_machines = st.sidebar.multiselect("Machine", machines, default=machines)

    shifts = sorted(work["shift"].dropna().unique())
    sel_shifts = st.sidebar.multiselect("Shift", shifts, default=shifts)

    lots = sorted(work["material_lot"].dropna().unique())
    sel_lots = st.sidebar.multiselect("Material Lot", lots, default=lots)

    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        d_start, d_end = date_range
        work = work[
            (work["start_time"].dt.date >= d_start)
            & (work["start_time"].dt.date <= d_end)
        ]

    if sel_products:
        work = work[work["product"].isin(sel_products)]
    if sel_machines:
        work = work[work["machine_id"].isin(sel_machines)]
    if sel_shifts:
        work = work[work["shift"].isin(sel_shifts)]
    if sel_lots:
        work = work[work["material_lot"].isin(sel_lots)]

    return work
