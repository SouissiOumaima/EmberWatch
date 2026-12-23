"""Alert storage. In-memory mock seeded from contracts/examples until PostGIS is wired."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel

from backend.app.config import get_settings
from emberwatch.common.contracts import Alert, AlertStatus


class DecisionKind(StrEnum):
    CONFIRM = "CONFIRM"
    DISMISS = "DISMISS"


class ReasonCode(StrEnum):
    """Why an operator dismissed an alert: the M4 false-alarm taxonomy.

    Same codes, in the same order, as `emberwatch.frame_detection.false_alarms.FalseAlarmCategory`
    and `Decision.reason_code` in contracts/openapi.yaml (checked by tests).
    """

    CLOUD = "cloud"
    FOG_LOW_CLOUD = "fog_low_cloud"
    HAZE = "haze"
    DUST = "dust"
    SUN_GLARE = "sun_glare"
    LENS_OBSTRUCTION = "lens_obstruction"
    INDUSTRIAL_AGRICULTURAL_SMOKE = "industrial_agricultural_smoke"
    VEHICLE_DUST = "vehicle_dust"
    OTHER = "other"


class Decision(BaseModel):
    decision: DecisionKind
    reason_code: ReasonCode | None = None
    reason: str | None = None
    operator: str | None = None


class AlreadyDecidedError(Exception):
    pass


class AlertService:
    def __init__(self) -> None:
        self._alerts: dict[UUID, Alert] = {}
        self.decisions: list[tuple[UUID, Decision]] = []
        # audit trail of the dashboard: when each alert reached the API, when it was decided
        self.received_at: dict[UUID, datetime] = {}
        self.decided_at: dict[UUID, datetime] = {}

    def seed_from_examples(self) -> None:
        path = get_settings().contracts_dir / "examples" / "alert.json"
        alert = Alert.model_validate(json.loads(path.read_text(encoding="utf-8")))
        self.add(alert)

    def add(self, alert: Alert) -> Alert:
        self._alerts[alert.alert_id] = alert
        self.received_at.setdefault(alert.alert_id, datetime.now(UTC))
        return alert

    def clear(self) -> None:
        """Forget every alert and decision (in-memory store only; used by the demo replay)."""
        self._alerts.clear()
        self.decisions.clear()
        self.received_at.clear()
        self.decided_at.clear()

    def list(self, status: AlertStatus | None = None, camera_id: str | None = None) -> list[Alert]:
        alerts = [
            a
            for a in self._alerts.values()
            if (status is None or a.status == status)
            and (camera_id is None or a.camera_id == camera_id)
        ]
        return sorted(alerts, key=lambda a: a.t_first_detection, reverse=True)

    def get(self, alert_id: UUID) -> Alert | None:
        return self._alerts.get(alert_id)

    def decide(self, alert_id: UUID, decision: Decision) -> Alert | None:
        alert = self._alerts.get(alert_id)
        if alert is None:
            return None
        if alert.status != AlertStatus.PENDING_CONFIRMATION:
            raise AlreadyDecidedError(str(alert_id))
        if decision.decision == DecisionKind.CONFIRM:
            status = AlertStatus.CONFIRMED
        else:
            status = AlertStatus.DISMISSED
        updated = alert.model_copy(update={"status": status})
        self._alerts[alert_id] = updated
        self.decisions.append((alert_id, decision))
        self.decided_at[alert_id] = datetime.now(UTC)
        return updated

    def history(self, alert_id: UUID) -> list[dict] | None:
        """Audit trail of one alert, oldest first: reception, then the decision if any."""
        if alert_id not in self._alerts:
            return None
        events = [{"kind": "received", "at": self.received_at.get(alert_id)}]
        for decided_id, decision in self.decisions:
            if decided_id == alert_id:
                at = self.decided_at.get(alert_id)
                events.append({"kind": "decision", "at": at, **decision.model_dump()})
        return events

    def decision_log(self) -> list[dict]:
        """Every decision with its alert, reception and decision times (for the statistics)."""
        log = []
        for alert_id, decision in self.decisions:
            alert = self._alerts.get(alert_id)
            log.append(
                {
                    "alert_id": alert_id,
                    "camera_id": alert.camera_id if alert else None,
                    "received_at": self.received_at.get(alert_id),
                    "decided_at": self.decided_at.get(alert_id),
                    **decision.model_dump(),
                }
            )
        return log


_service: AlertService | None = None


def get_alert_service() -> AlertService:
    global _service
    if _service is None:
        if get_settings().alerts_backend == "postgres":
            from backend.app.alerts.service_db import PostgresAlertService

            _service = PostgresAlertService()
        else:
            _service = AlertService()
        _service.seed_from_examples()
    return _service
