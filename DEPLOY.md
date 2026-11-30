# Deploying to Hugging Face Spaces (Docker SDK)

This repository is pre-configured for **Hugging Face Spaces** using the **Docker SDK** (non-root user `uid 1000`, port `7860`, read-only dashboard with automatic Demo Mode fallback).

---

## Step 1: Run ETL Locally First
The deployed Space is **read-only** and does **not** run ETL. Before deploying, populate your MongoDB Atlas and Neon/Supabase PostgreSQL databases from your laptop:

```bash
python -m etl.run
```

Commit the refreshed `data/demo/` snapshots (all files are < 10 MB; no Git LFS required).

---

## Step 2: Create a Hugging Face Space
1. Go to [https://huggingface.co/new-space](https://huggingface.co/new-space).
2. Enter a Space name (e.g., `manufacturing-defect-analytics`).
3. Select **Docker** as the Space SDK and **Blank** as the template.
4. Choose **CPU basic (free)** hardware and click **Create Space**.

---

## Step 3: Add Repository Secrets
In your Space, go to **Settings → Variables and secrets → New secret** and add:
- `MONGO_URI` — Your MongoDB Atlas connection string
- `MONGO_DB` — `manufacturing_qc`
- `POSTGRES_URL` — Your Neon/Supabase PostgreSQL connection string (`postgresql+psycopg2://...`)

> Secrets are injected into the container as environment variables and read first by `config.py`. Never commit `.env` to git.

---

## Step 4: Push Code to the Space
1. Generate a Hugging Face User Access Token with **Write** permission under **Settings → Access Tokens**.
2. Add the Space remote and push:
   ```bash
   git remote add hf https://huggingface.co/spaces/<your-username>/<your-space-name>
   git push hf main
   ```
   When prompted for a password, paste your HF Access Token.

---

## Step 5: Watch Build Logs & Test
1. Open the **Logs** tab in your Space to watch `docker build` install `requirements.txt` and start Streamlit on `0.0.0.0:7860`.
2. Once status shows **Running**, open the Space URL.
3. Navigate to **7. Architecture & Lineage** to verify the `/health` indicator:
   - `Postgres: OK`, `MongoDB: OK`, `Mode: LIVE` (or `Mode: DEMO` if secrets are omitted/unreachable).

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| **Build fails during `pip install`** | Version conflict or missing system lib | Check `Logs → Build`; `requirements.txt` uses `psycopg2-binary` which requires no compiler. |
| **Blank page or infinite loading** | CORS / XSRF flags missing | Ensure `Dockerfile` `CMD` includes `--server.enableCORS=false --server.enableXsrfProtection=false`. |
| **DB timeout on first load** | Free-tier Neon/Supabase DB was asleep | `utils/data_access.py` uses `connect_timeout=15` + 1 automatic retry; refresh once after 10s if needed. |
| **App shows `Demo mode` banner** | Secrets missing or IP allowlist blocked | Verify `MONGO_URI` and `POSTGRES_URL` in Space Settings, and ensure MongoDB Atlas Network Access allows `0.0.0.0/0` (HF Spaces use dynamic IPs). |
