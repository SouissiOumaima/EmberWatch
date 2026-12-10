"""Forecast storage, in memory.

Seeded from contracts/examples, then from the `Forecast` JSON records found in the forecasts
directory (`FORECASTS_DIR`, default `data/forecasts/`), where member 3's forecasts are dropped.
A relative `raster` path is resolved against the data directory (`DATA_DIR`), so the example
`forecasts/evt-0457_2024-07-19_prob.tif` is looked for in `data/forecasts/`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

from backend.app.config import get_settings
from emberwatch.common.contracts import Forecast


class ForecastService:
    def __init__(self) -> None:
        self._forecasts: dict[UUID, Forecast] = {}

    def seed_from_examples(self) -> None:
        path = get_settings().contracts_dir / "examples" / "forecast.json"
        forecast = Forecast.model_validate(json.loads(path.read_text(encoding="utf-8")))
        self._forecasts[forecast.forecast_id] = forecast

    def seed_from_dir(self, directory: Path) -> int:
        """Add every Forecast record (*.json) of `directory`; returns how many were added."""
        added = 0
        for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
            forecast = Forecast.model_validate(json.loads(path.read_text(encoding="utf-8")))
            self._forecasts[forecast.forecast_id] = forecast
            added += 1
        return added

    def raster_path(self, forecast: Forecast) -> Path | None:
        """Local path of the probability GeoTIFF, None for a URL."""
        if "://" in forecast.raster:
            return None
        path = Path(forecast.raster)
        return path if path.is_absolute() else get_settings().data_dir / path

    def list(self, fire_event_id: str | None = None) -> list[Forecast]:
        return [
            f
            for f in self._forecasts.values()
            if fire_event_id is None or f.fire_event_id == fire_event_id
        ]

    def get(self, forecast_id: UUID) -> Forecast | None:
        return self._forecasts.get(forecast_id)


_service: ForecastService | None = None


def forecasts_dir() -> Path:
    return Path(os.getenv("FORECASTS_DIR", get_settings().data_dir / "forecasts"))


def get_forecast_service() -> ForecastService:
    global _service
    if _service is None:
        _service = ForecastService()
        _service.seed_from_examples()
        _service.seed_from_dir(forecasts_dir())
    return _service
