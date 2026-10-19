"""Forecast storage. In-memory mock seeded from contracts/examples."""

from __future__ import annotations

import json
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

    def list(self, fire_event_id: str | None = None) -> list[Forecast]:
        return [
            f
            for f in self._forecasts.values()
            if fire_event_id is None or f.fire_event_id == fire_event_id
        ]

    def get(self, forecast_id: UUID) -> Forecast | None:
        return self._forecasts.get(forecast_id)


_service: ForecastService | None = None


def get_forecast_service() -> ForecastService:
    global _service
    if _service is None:
        _service = ForecastService()
        _service.seed_from_examples()
    return _service
