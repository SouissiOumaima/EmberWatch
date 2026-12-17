"""Routes of the operator platform, next to the alerts API (outside the I3 contract).

- `POST /auth/login`, `GET /auth/me`, `GET /users`: demonstration accounts with two roles,
  operator and admin. They are fixed in this file and documented in docs/demo.md: a
  prototype login for the defence, not an authentication system for production. Tokens live
  in memory and are lost when the API restarts. The I3 routes stay open, as before, so the
  worker keeps publishing without an account.
- `GET /alerts/{id}/history`, `GET /decisions`: audit trail (reception, decision, operator,
  times) kept by the alert service.
- `GET /alerts/{id}/evidence-box`: the alert box in the pixels of the preprocessed evidence
  frames (1856 x 1040), so the dashboard can draw it on the evidence images.
- `POST /cameras`, `PUT /cameras/{id}` (admin): add or edit a camera in memory, on top of the
  I5 file, which is never written.
"""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from backend.app.alerts.cameras import _cameras_or_503, set_camera
from backend.app.alerts.service import AlertService, get_alert_service
from emberwatch.common.contracts import CameraMeta
from emberwatch.temporal_detection.data.figlib import CROP_TOP, RESIZE

router = APIRouter(tags=["platform"])

Role = Literal["operator", "admin"]

# Demonstration accounts (docs/demo.md). Not for production.
DEMO_USERS: dict[str, dict[str, str]] = {
    "operateur": {
        "password": "emberwatch-operateur",
        "name": "Opérateur de démo",
        "role": "operator",
    },
    "admin": {"password": "emberwatch-admin", "name": "Administratrice de démo", "role": "admin"},
}
_tokens: dict[str, str] = {}


class Credentials(BaseModel):
    username: str
    password: str


class User(BaseModel):
    username: str
    name: str
    role: Role


class Session(BaseModel):
    token: str
    user: User


def _user(username: str) -> User:
    entry = DEMO_USERS[username]
    return User(username=username, name=entry["name"], role=entry["role"])


@router.post("/auth/login", response_model=Session)
def login(credentials: Credentials) -> Session:
    entry = DEMO_USERS.get(credentials.username)
    if entry is None or not hmac.compare_digest(entry["password"], credentials.password):
        raise HTTPException(status_code=401, detail="identifiant ou mot de passe incorrect")
    token = secrets.token_urlsafe(32)
    _tokens[token] = credentials.username
    return Session(token=token, user=_user(credentials.username))


def current_user(authorization: str | None = Header(default=None)) -> User:
    token = (authorization or "").removeprefix("Bearer ").strip()
    username = _tokens.get(token)
    if username is None:
        raise HTTPException(status_code=401, detail="connexion requise")
    return _user(username)


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="réservé aux administrateurs")
    return user


@router.get("/auth/me", response_model=User)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/users", response_model=list[User])
def list_users(_: User = Depends(admin_user)) -> list[User]:
    return [_user(name) for name in DEMO_USERS]


class HistoryEvent(BaseModel):
    kind: Literal["received", "decision"]
    at: datetime | None = None
    decision: str | None = None
    reason_code: str | None = None
    reason: str | None = None
    operator: str | None = None


class DecisionEntry(BaseModel):
    alert_id: UUID
    camera_id: str | None = None
    received_at: datetime | None = None
    decided_at: datetime | None = None
    decision: str
    reason_code: str | None = None
    reason: str | None = None
    operator: str | None = None


@router.get("/alerts/{alert_id}/history", response_model=list[HistoryEvent])
def alert_history(
    alert_id: UUID, service: AlertService = Depends(get_alert_service)
) -> list[HistoryEvent]:
    events = service.history(alert_id)
    if events is None:
        raise HTTPException(status_code=404, detail="alert not found")
    return [HistoryEvent.model_validate(e) for e in events]


@router.get("/decisions", response_model=list[DecisionEntry])
def decisions(service: AlertService = Depends(get_alert_service)) -> list[DecisionEntry]:
    return [DecisionEntry.model_validate(e) for e in service.decision_log()]


class EvidenceBox(BaseModel):
    frame_width: int
    frame_height: int
    box: list[float]
    original_size_known: bool


def box_in_evidence_frame(
    box: list[float], camera: CameraMeta, frame_size: tuple[int, int] | None
) -> list[float]:
    """Inverse of `frame_detection.replay.to_camera_pixels`: camera pixels -> preprocessed frame.

    One uniform scale about the image centre back to the original frame of the sequence
    (`rescale_box`, I2), then the resize of the preprocessing per axis and the sky crop.
    """
    orig_w, orig_h = frame_size or (camera.image_width, camera.image_height)
    scale = camera.image_width / orig_w
    resized_h, resized_w = RESIZE
    out = []
    for i, value in enumerate(box):
        if i % 2 == 0:  # x
            original = (value - camera.image_width / 2) / scale + orig_w / 2
            pre = original * resized_w / orig_w
            out.append(round(min(max(pre, 0.0), resized_w), 1))
        else:  # y
            original = (value - camera.image_height / 2) / scale + orig_h / 2
            pre = original * resized_h / orig_h - CROP_TOP
            out.append(round(min(max(pre, 0.0), resized_h - CROP_TOP), 1))
    return out


@router.get("/alerts/{alert_id}/evidence-box", response_model=EvidenceBox)
def evidence_box(alert_id: UUID, service: AlertService = Depends(get_alert_service)) -> EvidenceBox:
    from emberwatch.temporal_detection.frame_sizes import load_frame_sizes

    alert = service.get(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    camera = _cameras_or_503().get(alert.camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail="camera not in the I5 file")
    size = load_frame_sizes().get(alert.sequence_id or "")
    resized_h, resized_w = RESIZE
    return EvidenceBox(
        frame_width=resized_w,
        frame_height=resized_h - CROP_TOP,
        box=box_in_evidence_frame(alert.box, camera, size),
        original_size_known=size is not None,
    )


@router.post("/cameras", response_model=CameraMeta, status_code=201)
def add_camera(camera: CameraMeta, _: User = Depends(admin_user)) -> CameraMeta:
    if camera.camera_id in _cameras_or_503():
        raise HTTPException(status_code=409, detail="camera already exists")
    return set_camera(camera)


@router.put("/cameras/{camera_id}", response_model=CameraMeta)
def edit_camera(camera_id: str, camera: CameraMeta, _: User = Depends(admin_user)) -> CameraMeta:
    if camera.camera_id != camera_id:
        raise HTTPException(status_code=422, detail="camera_id of the body and the path differ")
    if camera_id not in _cameras_or_503():
        raise HTTPException(status_code=404, detail="camera not found")
    return set_camera(camera)
