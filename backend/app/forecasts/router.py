"""Forecast endpoints (see contracts/openapi.yaml)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.app.forecasts.raster import (
    ProbabilityRaster,
    RasterError,
    coarse_grid,
    colour_png,
    read_probability_geotiff,
    summary,
)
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


def _raster(forecast_id: UUID, service: ForecastService) -> ProbabilityRaster:
    forecast = service.get(forecast_id)
    if forecast is None:
        raise HTTPException(status_code=404, detail="forecast not found")
    path = service.raster_path(forecast)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="forecast raster not available")
    try:
        return read_probability_geotiff(path)
    except RasterError as error:
        detail = f"unsupported forecast raster: {error}"
        raise HTTPException(status_code=422, detail=detail) from None


@router.get("/forecasts/{forecast_id}/raster")
def get_forecast_raster_info(
    forecast_id: UUID, service: ForecastService = Depends(get_forecast_service)
) -> dict:
    """Bounds ([[south, west], [north, east]]), size and value range of the GeoTIFF."""
    return summary(_raster(forecast_id, service))


@router.get("/forecasts/{forecast_id}/grid")
def get_forecast_grid(
    forecast_id: UUID,
    max_cells: int = Query(64, ge=1, le=512),
    service: ForecastService = Depends(get_forecast_service),
) -> dict:
    """Coarse probability grid (block means) for the map layer: {bounds, probabilities}."""
    return coarse_grid(_raster(forecast_id, service), max_cells=max_cells)


@router.get("/forecasts/{forecast_id}/raster.png")
def get_forecast_png(
    forecast_id: UUID, service: ForecastService = Depends(get_forecast_service)
) -> Response:
    """Colour PNG of the probabilities (legend bins), georeferenced by the X-Bounds header."""
    raster = _raster(forecast_id, service)
    s, w = raster.bounds[0]
    n, e = raster.bounds[1]
    return Response(
        content=colour_png(raster),
        media_type="image/png",
        headers={"X-Bounds": f"{s},{w},{n},{e}", "Access-Control-Expose-Headers": "X-Bounds"},
    )
