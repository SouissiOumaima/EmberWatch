"""Forecast endpoints (see contracts/openapi.yaml)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from backend.app.forecasts.service import ForecastService, get_forecast_service
from emberwatch.common.contracts import Forecast

router = APIRouter(tags=["forecasts"])


@router.get("/forecasts", response_model=list[Forecast])
def list_forecasts(
    fire_event_id: str | None = None,
    service: ForecastService = Depends(get_forecast_service),
) -> list[Forecast]:
    return service.list(fire_event_id=fire_event_id)


@router.get("/forecasts/{forecast_id}", response_model=Forecast)
def get_forecast(
    forecast_id: UUID, service: ForecastService = Depends(get_forecast_service)
) -> Forecast:
    forecast = service.get(forecast_id)
    if forecast is None:
        raise HTTPException(status_code=404, detail="forecast not found")
    return forecast
