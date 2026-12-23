"""Creation of a new alert by the worker (member 1): store it once, push it once.

Used by the route `POST /alerts` (the worker runs in its own process and calls the API over
HTTP) and directly by code running in the API process (the demo replay). The alert is
validated as an `Alert` (contract I3), stored by the same service the REST routes read, and
pushed to every client of `/ws/alerts`, only when it is created.

Idempotence, for worker retries after a network error (the worker generates `alert_id`):
- new `alert_id`: stored and broadcast (`created=True`, HTTP 201);
- same `alert_id`, same content: nothing stored or broadcast, the stored alert is returned
  (`created=False`, HTTP 200);
- same `alert_id`, other content: `AlertConflictError` (HTTP 409).
"Same content" ignores `status`, which belongs to the operator: a retry that arrives after
the operator has decided returns the decided alert rather than a conflict.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from backend.app.alerts.service import AlertService, get_alert_service
from backend.app.alerts.ws import broadcaster
from emberwatch.common.contracts import Alert, AlertStatus


class AlertConflictError(ValueError):
    """An alert with this alert_id is already stored, with other content."""


DuplicateAlertError = AlertConflictError  # former name, kept for existing imports


class PublishResult(NamedTuple):
    alert: Alert
    created: bool


def same_content(stored: Alert, new: Alert) -> bool:
    """True when both alerts carry the same contract fields, the operator's status aside."""
    return stored.model_dump(mode="json", exclude={"status"}) == new.model_dump(
        mode="json", exclude={"status"}
    )


async def publish_alert(
    alert: Alert | dict[str, Any], service: AlertService | None = None
) -> PublishResult:
    """Validate, store and broadcast a new alert; a retry of a stored one changes nothing.

    A new alert must be PENDING_CONFIRMATION: the operator decides, not the worker.
    """
    alert = Alert.model_validate(alert)
    if alert.status != AlertStatus.PENDING_CONFIRMATION:
        raise ValueError("a new alert must be PENDING_CONFIRMATION")
    service = service or get_alert_service()
    stored = service.get(alert.alert_id)
    if stored is not None:
        if same_content(stored, alert):
            return PublishResult(stored, created=False)
        raise AlertConflictError(f"alert {alert.alert_id} already exists with other content")
    stored = service.add(alert)
    await broadcaster.broadcast(stored)
    return PublishResult(stored, created=True)
