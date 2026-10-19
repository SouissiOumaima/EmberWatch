"""FastAPI application. Both routers are registered here once; each scope edits only its router."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.alerts.router import router as alerts_router
from backend.app.config import get_settings
from backend.app.forecasts.router import router as forecasts_router
from emberwatch import __version__

app = FastAPI(title="EmberWatch API", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(alerts_router)
app.include_router(forecasts_router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
