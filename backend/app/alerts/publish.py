"""Entry point for the worker (member 1) to hand over a new alert.

The I3 contract (`contracts/openapi.yaml`) has no creation route: alerts are created by the
worker, and how it reaches the backend is not fixed yet (`docs/etat_equipe.md`). Until the team
decides, the worker calls this function directly, in the API process (for example as a replay
task started next to the API): the alert is validated as an `Alert`, stored by the same service
the REST routes read, and pushed to every client of `/ws/alerts`.

A worker running in a separate process with the in-memory store cannot use it (it would fill
its own store); that case needs either the PostGIS store plus a push from the API, or a
`POST /alerts` route added to the contract by the three members.
"""

from __future__ import annotations

from typing import Any

from backend.app.alerts.service import AlertService, get_alert_service
from backend.app.alerts.ws import broadcaster
from emberwatch.common.contracts import Alert, AlertStatus


class DuplicateAlertError(ValueError):
    """An alert with this alert_id is already stored."""


async def publish_alert(
    alert: Alert | dict[str, Any], service: AlertService | None = None
) -> Alert:
    """Validate, store and broadcast a new alert; returns the stored alert.

    A new alert must be PENDING_CONFIRMATION (the operator decides, not the worker), and its
    alert_id must be new: a worker retry with the same alert is refused rather than overwriting
    a decision already taken.
    """
    alert = Alert.model_validate(alert)
    if alert.status != AlertStatus.PENDING_CONFIRMATION:
        raise ValueError("a new alert must be PENDING_CONFIRMATION")
    service = service or get_alert_service()
    if service.get(alert.alert_id) is not None:
        raise DuplicateAlertError(str(alert.alert_id))
    stored = service.add(alert)
    await broadcaster.broadcast(stored)
    return stored
