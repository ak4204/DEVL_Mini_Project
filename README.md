---
title: Manufacturing Defect Root-Cause Dashboard
emoji: 🏭
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# 🏭 Manufacturing Defect Root-Cause Exploration

A full-stack data-engineering & quality analytics platform that unifies fragmented factory data (batches, machine settings, 15-minute sensor telemetry, raw-material lots, inspection outcomes, and maintenance logs) to investigate defect hotspots and rank statistical associations.

> ⚠️ **Methodological Caveat:** All ranked patterns represent **observed statistical associations, not proven root causes**. Findings require controlled engineering investigation.

---

## Problem Statement

A manufacturing plant tracks production batches, machine sensors, raw-material lots, inspection outcomes, and maintenance events in separate systems. Managers cannot consistently compare batches or machines, or separate confounded factors (e.g. a machine that both runs hotter and is overdue for maintenance).

This platform provides:
1. Automated validation & quarantine of malformed batch IDs, invalid inspection labels, out-of-range sensors, `defect_count > units_produced`, and >1h sensor gaps.
2. Units-weighted defect rates (`SUM(defects) / SUM(units_inspected)`) with explicit numerators and denominators across products, machines, shifts, material lots, and weeks.
3. Leakage-free rolling 24h/7d sensor summaries and time-since-maintenance features (`NaN` + `never_maintained` flag when unmaintained).
4. Statistical association ranking (Rate Ratio + 95% CI, chi-square with Benjamini-Hochberg FDR correction, and Binomial GLM adjusted odds ratios) with per-pattern traceable evidence CSVs.

---

## Architecture

```mermaid
flowchart LR
    GEN["Synthetic Factory Sources\n(data/generate.py)"] --> MONGO["MongoDB Atlas (M0)\nsensor_readings\ninspection_notes"]
    GEN --> PG_RAW["PostgreSQL (Neon/Supabase)\nbatches, inspections,\nmaintenance_events, material_lots"]
    MONGO --> ETL["Python ETL Pipeline\n(python -m etl.run)\nValidate -> Quarantine -> Features -> GLM"]
    PG_RAW --> ETL
    ETL --> PG_OUT["PostgreSQL Analytics\nbatch_analysis, quarantine,\nsensor_gaps, etl_run_log + 6 Views"]
    ETL --> DEMO["Offline Demo Snapshots\n(data/demo/)"]
    PG_OUT --> APP["Read-Only Streamlit App\n(app.py + 8 pages)"]
    MONGO --> APP
    DEMO -.->|Fallback if DB unreachable| APP
```

---

## Setup (MongoDB Atlas, PostgreSQL, `.env`)

1. **Create a `.env` file** from `.env.example`:
   ```bash
   cp .env.example .env
   ```
2. **Configure credentials** in `.env`:
   - `MONGO_URI`: MongoDB Atlas M0 connection string (`mongodb+srv://...`)
   - `MONGO_DB`: Database name (default: `manufacturing_qc`)
   - `POSTGRES_URL`: Neon or Supabase PostgreSQL connection string (`postgresql+psycopg2://...`)

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

---

## Running the ETL Pipeline

Run the ETL locally to generate data, load MongoDB Atlas & PostgreSQL, create SQL views, write `evidence/*.csv`, and refresh `data/demo/` snapshots:

```bash
python -m etl.run
```

To run offline without remote databases (generates `data/demo/` snapshots and `evidence/*.csv`):

```bash
python -m etl.run --demo-only
```

---

## Running the Dashboard & Tests

```bash
# Run unit tests
pytest -v

# Launch the 8-page read-only Streamlit dashboard
streamlit run app.py --server.port 7860
```

---

## Deployment (Hugging Face Spaces — Docker SDK)

See [DEPLOY.md](DEPLOY.md) for complete step-by-step instructions to deploy to Hugging Face Spaces (free CPU, Docker SDK, port `7860`).

---

## Screenshots

- _Overview & Weekly Trend:_ `(placeholder — add screenshot after deployment)`
- _Hotspots Matrix & Ranked Associations:_ `(placeholder — add screenshot after deployment)`
- _Architecture, Health & SQL Explorer:_ `(placeholder — add screenshot after deployment)`

---

## Limitations

- **Synthetic Data:** Production, sensor, maintenance, and inspection records are simulated with planted effects (`M03`, `Night` shift, `LOT-002`, extreme temperatures, >30 days since maintenance) plus realistic noise.
- **Association ≠ Causation:** Even with Binomial GLM adjustment for confounding, observational associations cannot prove causality without controlled experiments or A/B trials on the shop floor.
