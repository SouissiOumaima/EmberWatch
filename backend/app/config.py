"""Runtime settings read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql+psycopg://emberwatch:emberwatch@localhost:5432/emberwatch"
    api_port: int = 8000
    data_dir: Path = REPO_ROOT / "data"
    contracts_dir: Path = REPO_ROOT / "contracts"
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173"])
    alerts_backend: str = "memory"


@lru_cache
def get_settings() -> Settings:
    """Build settings once from the environment (defaults suit local development)."""
    defaults = Settings()
    origins = os.getenv("CORS_ORIGINS")
    return Settings(
        database_url=os.getenv("DATABASE_URL", defaults.database_url),
        api_port=int(os.getenv("API_PORT", defaults.api_port)),
        data_dir=Path(os.getenv("DATA_DIR", defaults.data_dir)),
        contracts_dir=Path(os.getenv("CONTRACTS_DIR", defaults.contracts_dir)),
        cors_origins=origins.split(",") if origins else defaults.cors_origins,
        alerts_backend=os.getenv("ALERTS_BACKEND", defaults.alerts_backend),
    )
