"""Database tables for alerts and operator decisions."""

from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


class AlertRow(Base):
    __tablename__ = "alerts"

    alert_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    schema_version: Mapped[str] = mapped_column(String(8))
    camera_id: Mapped[str] = mapped_column(String(64), index=True)
    sequence_id: Mapped[str | None] = mapped_column(String(128))
    t_first_detection: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    box: Mapped[list[float]] = mapped_column(JSON)
    tiles: Mapped[list[int]] = mapped_column(JSON, default=list)
    evidence_frames: Mapped[list[str]] = mapped_column(JSON, default=list)
    bearing_deg: Mapped[float | None] = mapped_column(Float)
    elevation_deg: Mapped[float | None] = mapped_column(Float)
    location = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    uncertainty_m: Mapped[float | None] = mapped_column(Float)
    location_method: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), index=True)
    models: Mapped[dict[str, str]] = mapped_column(JSON)


class DecisionRow(Base):
    """Audit log of operator actions on alerts."""

    __tablename__ = "alert_decisions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.alert_id"), index=True)
    decision: Mapped[str] = mapped_column(String(16))
    # Structured dismissal reason (M4 false-alarm taxonomy). No CHECK constraint yet: the
    # list of codes is validated by the API (ReasonCode) until the team freezes it.
    reason_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(256))
    operator: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
