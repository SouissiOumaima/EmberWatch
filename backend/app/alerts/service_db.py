"""PostGIS-backed alert storage and audit log (same interface as the in-memory AlertService)."""

from __future__ import annotations

import json
from datetime import UTC
from uuid import UUID

from geoalchemy2 import WKTElement
from sqlalchemy import func, select

from backend.app.alerts.models import AlertRow, DecisionRow
from backend.app.alerts.service import AlreadyDecidedError, Decision, DecisionKind
from backend.app.config import get_settings
from backend.app.db import Base, get_engine, get_sessionmaker
from emberwatch.common.contracts import Alert, AlertStatus, Location, LocationMethod


def _select_alerts():
    return select(AlertRow, func.ST_X(AlertRow.location), func.ST_Y(AlertRow.location))


def _to_row(alert: Alert) -> AlertRow:
    loc = alert.location
    return AlertRow(
        alert_id=alert.alert_id,
        schema_version=alert.schema_version,
        camera_id=alert.camera_id,
        sequence_id=alert.sequence_id,
        t_first_detection=alert.t_first_detection,
        confidence=alert.confidence,
        box=alert.box,
        tiles=alert.tiles,
        evidence_frames=alert.evidence_frames,
        bearing_deg=alert.bearing_deg,
        elevation_deg=alert.elevation_deg,
        location=WKTElement(f"POINT({loc.lon} {loc.lat})", srid=4326) if loc else None,
        uncertainty_m=loc.uncertainty_m if loc else None,
        location_method=loc.method.value if loc else None,
        status=alert.status.value,
        models=alert.models,
    )


def _to_alert(row: AlertRow, lon: float | None, lat: float | None) -> Alert:
    location = None
    if lon is not None and lat is not None:
        location = Location(
            lat=lat,
            lon=lon,
            uncertainty_m=row.uncertainty_m or 0.0,
            method=LocationMethod(row.location_method),
        )
    return Alert(
        schema_version=row.schema_version,
        alert_id=row.alert_id,
        camera_id=row.camera_id,
        sequence_id=row.sequence_id,
        t_first_detection=row.t_first_detection.astimezone(UTC),
        confidence=row.confidence,
        box=row.box,
        tiles=row.tiles,
        evidence_frames=row.evidence_frames,
        bearing_deg=row.bearing_deg,
        elevation_deg=row.elevation_deg,
        location=location,
        status=AlertStatus(row.status),
        models=row.models,
    )


class PostgresAlertService:
    def __init__(self) -> None:
        Base.metadata.create_all(get_engine())
        self._sessionmaker = get_sessionmaker()

    def seed_from_examples(self) -> None:
        if self.list():
            return
        path = get_settings().contracts_dir / "examples" / "alert.json"
        self.add(Alert.model_validate(json.loads(path.read_text(encoding="utf-8"))))

    def add(self, alert: Alert) -> Alert:
        with self._sessionmaker() as session:
            session.add(_to_row(alert))
            session.commit()
        return alert

    def list(self, status: AlertStatus | None = None, camera_id: str | None = None) -> list[Alert]:
        stmt = _select_alerts().order_by(AlertRow.t_first_detection.desc())
        if status is not None:
            stmt = stmt.where(AlertRow.status == status.value)
        if camera_id is not None:
            stmt = stmt.where(AlertRow.camera_id == camera_id)
        with self._sessionmaker() as session:
            return [_to_alert(row, lon, lat) for row, lon, lat in session.execute(stmt)]

    def get(self, alert_id: UUID) -> Alert | None:
        stmt = _select_alerts().where(AlertRow.alert_id == alert_id)
        with self._sessionmaker() as session:
            found = session.execute(stmt).first()
        return _to_alert(*found) if found else None

    def decide(self, alert_id: UUID, decision: Decision) -> Alert | None:
        with self._sessionmaker() as session:
            row = session.get(AlertRow, alert_id, with_for_update=True)
            if row is None:
                return None
            if row.status != AlertStatus.PENDING_CONFIRMATION.value:
                raise AlreadyDecidedError(str(alert_id))
            confirmed = decision.decision == DecisionKind.CONFIRM
            row.status = (AlertStatus.CONFIRMED if confirmed else AlertStatus.DISMISSED).value
            session.add(
                DecisionRow(
                    alert_id=alert_id,
                    decision=decision.decision.value,
                    reason_code=decision.reason_code.value if decision.reason_code else None,
                    reason=decision.reason,
                    operator=decision.operator,
                )
            )
            session.commit()
        return self.get(alert_id)

    def _decision_rows(self, alert_id: UUID | None = None):
        stmt = select(DecisionRow, AlertRow.camera_id).join(
            AlertRow, AlertRow.alert_id == DecisionRow.alert_id
        )
        if alert_id is not None:
            stmt = stmt.where(DecisionRow.alert_id == alert_id)
        with self._sessionmaker() as session:
            return list(session.execute(stmt.order_by(DecisionRow.decided_at)))

    @staticmethod
    def _decision_fields(row: DecisionRow) -> dict:
        return {
            "decision": row.decision,
            "reason_code": row.reason_code,
            "reason": row.reason,
            "operator": row.operator,
        }

    def history(self, alert_id: UUID) -> list[dict] | None:
        """Audit trail of one alert from the decision table (reception time is not stored)."""
        if self.get(alert_id) is None:
            return None
        events = [{"kind": "received", "at": None}]
        for row, _camera in self._decision_rows(alert_id):
            events.append({"kind": "decision", "at": row.decided_at, **self._decision_fields(row)})
        return events

    def decision_log(self) -> list[dict]:
        return [
            {
                "alert_id": row.alert_id,
                "camera_id": camera,
                "received_at": None,
                "decided_at": row.decided_at,
                **self._decision_fields(row),
            }
            for row, camera in self._decision_rows()
        ]
