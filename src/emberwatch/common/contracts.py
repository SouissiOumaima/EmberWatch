"""Pydantic models of the shared data contract (see contracts/README.md)."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0"

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Box(_Record):
    """Axis-aligned box in original frame pixels."""

    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float
    y2: float

    @field_validator("x2")
    @classmethod
    def _x2_after_x1(cls, v: float, info) -> float:
        if v <= info.data.get("x1", 0):
            raise ValueError("x2 must be greater than x1")
        return v

    @field_validator("y2")
    @classmethod
    def _y2_after_y1(cls, v: float, info) -> float:
        if v <= info.data.get("y1", 0):
            raise ValueError("y2 must be greater than y1")
        return v

    @classmethod
    def from_list(cls, values: list[float]) -> Box:
        """Build a box from the contract format `[x1, y1, x2, y2]`."""
        if len(values) != 4:
            raise ValueError("box must have exactly 4 values")
        x1, y1, x2, y2 = values
        return cls(x1=x1, y1=y1, x2=x2, y2=y2)

    def to_list(self) -> list[float]:
        return [self.x1, self.y1, self.x2, self.y2]

    @property
    def center(self) -> tuple[float, float]:
        return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2

    @property
    def bottom_center(self) -> tuple[float, float]:
        """Point used as the plume base for geolocation."""
        return (self.x1 + self.x2) / 2, self.y2


class CameraMeta(_Record):
    """Static metadata of a tower camera."""

    camera_id: str = Field(min_length=1)
    lat: Latitude
    lon: Longitude
    height_m: float = Field(description="Camera height above sea level (m).")
    heading_deg: float = Field(ge=0, lt=360, description="Azimuth of the image centre.")
    hfov_deg: float = Field(gt=0, lt=180)
    vfov_deg: float = Field(gt=0, lt=180)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    tilt_deg: float = 0.0
    viewpoint: str | None = Field(
        default=None, min_length=1, description="Site and direction shared by several camera ids."
    )
    orientation_uncertain: bool = False


class LocationMethod(StrEnum):
    DEM_RAY = "DEM_RAY"
    CAMERA_POSITION = "CAMERA_POSITION"
    TRIANGULATION = "TRIANGULATION"


class Location(_Record):
    """Estimated ground position of a smoke plume (WGS84)."""

    lat: Latitude
    lon: Longitude
    uncertainty_m: float = Field(ge=0)
    method: LocationMethod


class AlertStatus(StrEnum):
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"


class Alert(_Record):
    """Smoke alert (M3 + M5), contract section 8.1."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    alert_id: UUID = Field(default_factory=uuid4)
    camera_id: str = Field(min_length=1)
    sequence_id: str | None = None
    t_first_detection: datetime
    confidence: float = Field(ge=0, le=1)
    box: list[float] = Field(min_length=4, max_length=4)
    tiles: list[int] = Field(default_factory=list)
    evidence_frames: list[str] = Field(default_factory=list)
    bearing_deg: float | None = Field(default=None, ge=0, lt=360)
    elevation_deg: float | None = Field(default=None, ge=-90, le=90)
    location: Location | None = None
    status: AlertStatus = AlertStatus.PENDING_CONFIRMATION
    models: dict[str, str] = Field(min_length=1)

    @field_validator("box")
    @classmethod
    def _valid_box(cls, v: list[float]) -> list[float]:
        Box.from_list(v)
        return v

    @field_validator("t_first_detection")
    @classmethod
    def _utc_only(cls, v: datetime) -> datetime:
        if v.tzinfo is None or v.utcoffset().total_seconds() != 0:
            raise ValueError("t_first_detection must be in UTC")
        return v


class Forecast(_Record):
    """Next-day spread forecast (M6), contract section 8.2."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    forecast_id: UUID = Field(default_factory=uuid4)
    fire_event_id: str = Field(min_length=1)
    issued_for: date
    input_days: int = Field(ge=1)
    raster: str
    crs: str = Field(pattern=r"^EPSG:\d+$")
    resolution_m: float = Field(gt=0)
    value: Literal["probability_of_fire_next_day"] = "probability_of_fire_next_day"
    calibrated: bool
    model: str = Field(min_length=1)
    top_drivers: list[str] = Field(default_factory=list)
