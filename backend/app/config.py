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


def cors_origins_from_env(origins: str | None, public_url: str | None) -> list[str]:
    """CORS origins: CORS_ORIGINS (comma-separated) or the default, plus PUBLIC_URL when set.

    PUBLIC_URL is the address other devices use to open the dashboard (e.g. a phone on the
    same Wi-Fi scanning a field-mission QR code), so the API must accept it as an origin.
    """
    allowed = [o.strip() for o in origins.split(",") if o.strip()] if origins else []
    if not allowed:
        allowed = list(Settings().cors_origins)
    if public_url and public_url.strip():
        public = public_url.strip().rstrip("/")
        if public not in allowed:
            allowed.append(public)
    return allowed


@lru_cache
def get_settings() -> Settings:
    """Build settings once from the environment (defaults suit local development)."""
    defaults = Settings()
    return Settings(
        database_url=os.getenv("DATABASE_URL", defaults.database_url),
        api_port=int(os.getenv("API_PORT", defaults.api_port)),
        data_dir=Path(os.getenv("DATA_DIR", defaults.data_dir)),
        contracts_dir=Path(os.getenv("CONTRACTS_DIR", defaults.contracts_dir)),
        cors_origins=cors_origins_from_env(os.getenv("CORS_ORIGINS"), os.getenv("PUBLIC_URL")),
        alerts_backend=os.getenv("ALERTS_BACKEND", defaults.alerts_backend),
    )
