"""Alerts endpoints (I3, see contracts/openapi.yaml).

Logins: the frozen I3 contract declares no authentication, and the worker posts its alerts
without one. With `EMBERWATCH_REQUIRE_LOGIN=1` (set by the demo replay) reading the alerts and
deciding need a valid session of Saher; without it they stay open as in the contract. In both
cases a request that carries a session is checked, and the operator of a decision is the
logged-in user, never the name sent in the body.
"""

from __future__ import annotations

import os
from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Response,
    WebSocket,
    WebSocketDisconnect,
)

from backend.app.alerts.accounts import AccountStore, get_account_store
from backend.app.alerts.cameras import router as cameras_router
from backend.app.alerts.operations import router as operations_router
from backend.app.alerts.platform import User, current_user
from backend.app.alerts.platform import router as platform_router
from backend.app.alerts.publish import AlertConflictError, publish_alert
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
# Operator platform (login, audit trail, evidence box, camera edits); outside the I3 contract.
router.include_router(platform_router)
router.include_router(operations_router)


def login_required() -> bool:
    return os.getenv("EMBERWATCH_REQUIRE_LOGIN", "0") == "1"


def session_user(
    authorization: str | None = Header(default=None),
    store: AccountStore = Depends(get_account_store),
) -> User | None:
    """The logged-in user if the request carries a session (checked), else None when allowed."""
    if authorization or login_required():
        return current_user(authorization, store)
    return None


@router.get("/alerts", response_model=list[Alert])
def list_alerts(
    status: AlertStatus | None = None,
    camera_id: str | None = None,
    _: User | None = Depends(session_user),
    service: AlertService = Depends(get_alert_service),
) -> list[Alert]:
    return service.list(status=status, camera_id=camera_id)


class NewAlert(Alert):
    """Body of POST /alerts: a complete Alert. The fields required by alert.schema.json have no
    default here, so the worker must send them; alert_id in particular comes from the worker,
    which makes a retry recognisable."""

    schema_version: Literal["1.0"]
    alert_id: UUID
    status: AlertStatus


@router.post(
    "/alerts",
    response_model=Alert,
    status_code=201,
    responses={
        200: {"description": "Same alert_id and content already stored (retry): no change"},
        409: {"description": "Same alert_id already stored with other content"},
        422: {"description": "Body is not a valid new alert"},
    },
)
async def create_alert(
    alert: NewAlert, response: Response, service: AlertService = Depends(get_alert_service)
) -> Alert:
    """Store a new alert from the worker and push it on /ws/alerts (on creation only)."""
    try:
        result = await publish_alert(Alert.model_validate(alert.model_dump()), service)
    except AlertConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if not result.created:
        response.status_code = 200
    return result.alert


@router.get("/alerts/{alert_id}", response_model=Alert)
def get_alert(
    alert_id: UUID,
    _: User | None = Depends(session_user),
    service: AlertService = Depends(get_alert_service),
) -> Alert:
    alert = service.get(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    return alert


@router.post("/alerts/{alert_id}/decision", response_model=Alert)
async def decide_alert(
    alert_id: UUID,
    decision: Decision,
    user: User | None = Depends(session_user),
    service: AlertService = Depends(get_alert_service),
) -> Alert:
    if user is not None:  # the decision is signed by the session, not by the request body
        decision = decision.model_copy(update={"operator": user.username})
    try:
        alert = service.decide(alert_id, decision)
    except AlreadyDecidedError:
        raise HTTPException(status_code=409, detail="alert already decided") from None
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    try:  # the audit log never blocks a decision
        detail = decision.reason_code or decision.reason
        get_account_store().audit(
            decision.operator or "inconnu",
            "décision",
            "alerte confirmée" if decision.decision.value == "CONFIRM" else "alerte rejetée",
            str(alert_id),
            detail,
        )
    except Exception:
        pass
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
