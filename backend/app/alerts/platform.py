"""Routes of Saher, the operator platform of EmberWatch, next to the alerts API (outside I3).

- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`: accounts
  stored in a database with bcrypt hashes (`accounts.py`). A new account waits for an admin.
  Tokens live in memory and are lost when the API restarts (the user logs in again). The I3
  routes stay open, as before, so the worker keeps publishing without an account.
- `GET /users`, `PATCH /users/{username}` (admin): validate, refuse, disable an account or
  change its role.
- Password reset, profile, audit, health, missions: operations.py.
- `GET /alerts/{id}/history`, `GET /decisions`: audit trail (reception, decision, operator,
  times) kept by the alert service.
- `GET /alerts/{id}/evidence-box`: the alert box in the pixels of the preprocessed evidence
  frames (1856 x 1040), so the dashboard can draw it on the evidence images.
- `POST /cameras`, `PUT /cameras/{id}` (admin): add or edit a camera in memory, on top of the
  I5 file, which is never written.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from backend.app.alerts.accounts import (
    Account,
    AccountError,
    AccountStore,
    Role,
    Status,
    get_account_store,
)
from backend.app.alerts.cameras import _cameras_or_503, set_camera
from backend.app.alerts.service import AlertService, get_alert_service
from emberwatch.common.contracts import CameraMeta
from emberwatch.temporal_detection.data.figlib import CROP_TOP, RESIZE

router = APIRouter(tags=["platform"])

_tokens: dict[str, str] = {}


class Credentials(BaseModel):
    username: str
    password: str


class Registration(BaseModel):
    name: str = Field(max_length=120)
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    requested_role: Role = "operator"


class User(BaseModel):
    username: str
    name: str
    role: Role
    email: str | None = None
    status: Status = "active"
    requested_role: Role | None = None
    created_at: datetime | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    phone: str | None = None
    organization: str | None = None
    has_photo: bool = False
    last_login_at: datetime | None = None


class Session(BaseModel):
    token: str
    user: User


class Review(BaseModel):
    status: Literal["active", "rejected", "disabled"] | None = None
    role: Role | None = None


def _user(account: Account) -> User:
    return User.model_validate(account, from_attributes=True)


def _refuse(error: AccountError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


@router.post("/auth/register", response_model=User, status_code=201)
def register(registration: Registration, store: AccountStore = Depends(get_account_store)) -> User:
    try:
        account = store.register(
            registration.name,
            registration.email,
            registration.password,
            registration.requested_role,
        )
    except AccountError as error:
        raise _refuse(error) from error
    store.audit(account.username, "compte", "demande de compte", account.username)
    return _user(account)


@router.post("/auth/login", response_model=Session)
def login(credentials: Credentials, store: AccountStore = Depends(get_account_store)) -> Session:
    try:
        account = store.authenticate(credentials.username, credentials.password)
    except AccountError as error:
        raise _refuse(error) from error
    token = secrets.token_urlsafe(32)
    _tokens[token] = account.username
    store.audit(account.username, "connexion", "connexion")
    return Session(token=token, user=_user(account))


def _token(authorization: str | None) -> str:
    return (authorization or "").removeprefix("Bearer ").strip()


def current_user(
    authorization: str | None = Header(default=None),
    store: AccountStore = Depends(get_account_store),
) -> User:
    username = _tokens.get(_token(authorization))
    account = store.get(username) if username else None
    if account is None or account.status != "active":
        raise HTTPException(status_code=401, detail="connexion requise")
    return _user(account)


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="réservé aux administrateurs")
    return user


@router.post("/auth/logout", status_code=204)
def logout(authorization: str | None = Header(default=None)) -> None:
    _tokens.pop(_token(authorization), None)


@router.get("/auth/me", response_model=User)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/users", response_model=list[User])
def list_users(
    _: User = Depends(admin_user), store: AccountStore = Depends(get_account_store)
) -> list[User]:
    return [_user(account) for account in store.list()]


@router.patch("/users/{username}", response_model=User)
def review_user(
    username: str,
    review: Review,
    admin: User = Depends(admin_user),
    store: AccountStore = Depends(get_account_store),
) -> User:
    try:
        account = store.review(username, admin.username, status=review.status, role=review.role)
    except AccountError as error:
        raise _refuse(error) from error
    if account.status != "active":
        for token in [t for t, name in _tokens.items() if name == username]:
            del _tokens[token]
    change = ", ".join(f"{k} = {v}" for k, v in review.model_dump(exclude_none=True).items())
    store.audit(admin.username, "compte", "compte revu", username, change)
    return _user(account)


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
    alert_id: UUID,
    _: User = Depends(current_user),
    service: AlertService = Depends(get_alert_service),
) -> list[HistoryEvent]:
    events = service.history(alert_id)
    if events is None:
        raise HTTPException(status_code=404, detail="alert not found")
    return [HistoryEvent.model_validate(e) for e in events]


@router.get("/decisions", response_model=list[DecisionEntry])
def decisions(
    _: User = Depends(current_user), service: AlertService = Depends(get_alert_service)
) -> list[DecisionEntry]:
    """Every decision with the operator's name: for logged-in users only."""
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
def add_camera(
    camera: CameraMeta,
    admin: User = Depends(admin_user),
    store: AccountStore = Depends(get_account_store),
) -> CameraMeta:
    if camera.camera_id in _cameras_or_503():
        raise HTTPException(status_code=409, detail="camera already exists")
    store.audit(admin.username, "caméra", "caméra ajoutée", camera.camera_id)
    return set_camera(camera)


@router.put("/cameras/{camera_id}", response_model=CameraMeta)
def edit_camera(
    camera_id: str,
    camera: CameraMeta,
    admin: User = Depends(admin_user),
    store: AccountStore = Depends(get_account_store),
) -> CameraMeta:
    if camera.camera_id != camera_id:
        raise HTTPException(status_code=422, detail="camera_id of the body and the path differ")
    if camera_id not in _cameras_or_503():
        raise HTTPException(status_code=404, detail="camera not found")
    store.audit(admin.username, "caméra", "caméra modifiée", camera_id)
    return set_camera(camera)
