"""Configuration loader for Manufacturing Defect Root-Cause Exploration.

Priority order:
1. os.environ (HF Spaces secrets / Docker environment variables)
2. st.secrets (Streamlit Cloud, wrapped in try/except)
3. .env via python-dotenv (local development)

Never prints or logs secret values.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _get_secret(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read a config key following os.environ -> st.secrets -> .env priority."""
    val = os.environ.get(key)
    if val is not None and val != "":
        return val

    try:
        import streamlit as st

        if key in st.secrets:
            sec_val = str(st.secrets[key])
            if sec_val:
                return sec_val
    except Exception:
        pass

    return default


@dataclass(frozen=True)
class AppConfig:
    mongo_uri: str
    mongo_db: str
    postgres_url: str

    @property
    def has_mongo(self) -> bool:
        return bool(self.mongo_uri and "<" not in self.mongo_uri)

    @property
    def has_postgres(self) -> bool:
        return bool(self.postgres_url and "<" not in self.postgres_url)


def load_config() -> AppConfig:
    """Return the resolved application configuration."""
    return AppConfig(
        mongo_uri=_get_secret("MONGO_URI", "") or "",
        mongo_db=_get_secret("MONGO_DB", "manufacturing_qc") or "manufacturing_qc",
        postgres_url=_get_secret("POSTGRES_URL", "") or "",
    )
