"""Alerts endpoints (I3, see contracts/openapi.yaml)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect

from backend.app.alerts.cameras import router as cameras_router
from backend.app.alerts.service import (
    AlertService,
    AlreadyDecidedError,
    Decision,
    get_alert_service,
)
from backend.app.alerts.ws import broadcaster
from emberwatch.common.contracts import Alert, AlertStatus

router = APIRouter(tags=["alerts"])
# Camera metadata (I5, read only) is served next to the alerts; main.py stays unchanged.
router.include_router(cameras_router)


@router.get("/alerts", response_model=list[Alert])
def list_alerts(
    status: AlertStatus | None = None,
    camera_id: str | None = None,
    service: AlertService = Depends(get_alert_service),
) -> list[Alert]:
    return service.list(status=status, camera_id=camera_id)


@router.get("/alerts/{alert_id}", response_model=Alert)
def get_alert(alert_id: UUID, service: AlertService = Depends(get_alert_service)) -> Alert:
    alert = service.get(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    return alert


@router.post("/alerts/{alert_id}/decision", response_model=Alert)
async def decide_alert(
    alert_id: UUID, decision: Decision, service: AlertService = Depends(get_alert_service)
) -> Alert:
    try:
        alert = service.decide(alert_id, decision)
    except AlreadyDecidedError:
        raise HTTPException(status_code=409, detail="alert already decided") from None
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    await broadcaster.broadcast(alert)
    return alert


@router.websocket("/ws/alerts")
async def alerts_ws(websocket: WebSocket) -> None:
    """Send current pending alerts on connect, then push every change."""
    await broadcaster.connect(websocket)
    service = get_alert_service()
    for alert in service.list(status=AlertStatus.PENDING_CONFIRMATION):
        await websocket.send_text(alert.model_dump_json())
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        broadcaster.disconnect(websocket)
