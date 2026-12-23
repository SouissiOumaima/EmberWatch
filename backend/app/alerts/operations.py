"""Operations routes of Saher, the platform of EmberWatch (outside the I3 contract).

- Profile: `GET/PUT /auth/me/profile`, `PUT /auth/me/photo` (square JPEG/PNG sent as a data URL,
  at most 512 KB, re-encoded to 256 x 256, stored in `PROFILE_PHOTOS_DIR`, default
  `data/profile_photos`, outside git), `GET /users/{username}/photo`, `POST /auth/me/password`.
- Password reset: `POST /auth/password-reset` sends a one-time link (30 min) when SMTP is set
  (mailer.py), `POST /auth/password-reset/confirm`; admin: `POST /users/{username}/reset-link`
  gives the link to hand over (and e-mails it when SMTP is set). `GET /users/{username}/card`:
  details, last login, number of decisions.
- `GET /audit` (admin): who did what and when (logins, decisions, accounts, cameras, missions).
- `GET /health/system` (admin): uptime, WebSocket clients, alerts per hour, display latency
  reported by the dashboards (`POST /metrics/display`).
- `GET /lab/threshold` (admin): the FIgLib evaluations of the repository, as they are.
- `GET /alerts/{id}/triangulation`: intersection with an alert of another camera (triangulation.py).
- `GET /alerts/timeline`: reception and decision times of every alert, for the replay mode.
- Field missions: `POST /alerts/{id}/mission`, `GET /missions`, `GET /field/{token}` and
  `POST /field/{token}/status` (no login: the token is the key, 12 h), pushed on `/ws/platform`.
"""

from __future__ import annotations

import base64
import binascii
import csv
import io
import json
import os
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from backend.app.alerts.accounts import (
    RESET_VALIDITY,
    AccountError,
    AccountStore,
    get_account_store,
)
from backend.app.alerts.cameras import _cameras_or_503
from backend.app.alerts.mailer import mail_configured, public_url, reset_email, send_email
from backend.app.alerts.platform import User, admin_user, current_user
from backend.app.alerts.service import AlertService, get_alert_service
from backend.app.alerts.triangulation import (
    ellipse_polygon,
    settings,
    sight_from_box,
    triangulate,
)
from backend.app.alerts.ws import broadcaster
from backend.app.config import get_settings
from emberwatch.common.contracts import AlertStatus

router = APIRouter(tags=["operations"])
STARTED_AT = time.time()
PHOTO_MAX_BYTES = 512 * 1024
PHOTO_SIZE = 256


def _refuse(error: AccountError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


# ---------- live channel of the platform (missions) ----------


class PlatformChannel:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def send(self, event: dict) -> None:
        for client in list(self.clients):
            try:
                await client.send_text(json.dumps(event, default=str))
            except Exception:
                self.clients.discard(client)


channel = PlatformChannel()


@router.websocket("/ws/platform")
async def platform_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    channel.clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        channel.clients.discard(websocket)


# ---------- profile ----------


class Profile(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    organization: str | None = Field(default=None, max_length=120)


class Photo(BaseModel):
    data_url: str = Field(max_length=800_000)


class PasswordChange(BaseModel):
    old_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


def photos_dir() -> Path:
    return Path(os.getenv("PROFILE_PHOTOS_DIR", get_settings().data_dir / "profile_photos"))


def _user_of(account) -> User:
    return User.model_validate(account, from_attributes=True)


@router.get("/auth/me/profile", response_model=User)
def my_profile(user: User = Depends(current_user)) -> User:
    return user


@router.put("/auth/me/profile", response_model=User)
def edit_profile(
    profile: Profile,
    user: User = Depends(current_user),
    store: AccountStore = Depends(get_account_store),
) -> User:
    try:
        account = store.update_profile(user.username, **profile.model_dump())
    except AccountError as error:
        raise _refuse(error) from error
    store.audit(user.username, "compte", "profil modifié", user.username)
    return _user_of(account)


def decode_photo(data_url: str) -> bytes:
    """JPEG or PNG data URL -> square 256 x 256 JPEG; refuses anything else."""
    header, _, payload = data_url.partition(",")
    if header not in ("data:image/jpeg;base64", "data:image/png;base64"):
        raise HTTPException(status_code=422, detail="photo : JPEG ou PNG attendu")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as error:
        raise HTTPException(status_code=422, detail="photo illisible") from error
    if len(raw) > PHOTO_MAX_BYTES:
        raise HTTPException(status_code=413, detail="photo trop lourde (512 Ko au plus)")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image = image.convert("RGB")
            side = min(image.size)
            left, top = (image.width - side) // 2, (image.height - side) // 2
            square = image.crop((left, top, left + side, top + side))
            square = square.resize((PHOTO_SIZE, PHOTO_SIZE), Image.LANCZOS)
            out = io.BytesIO()
            square.save(out, "JPEG", quality=88)
            return out.getvalue()
    except (UnidentifiedImageError, OSError) as error:
        raise HTTPException(status_code=422, detail="photo illisible") from error


@router.put("/auth/me/photo", response_model=User)
def set_photo(
    photo: Photo,
    user: User = Depends(current_user),
    store: AccountStore = Depends(get_account_store),
) -> User:
    data = decode_photo(photo.data_url)
    folder = photos_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{os.urandom(8).hex()}.jpg"
    (folder / name).write_bytes(data)
    old = store.photo_name(user.username)
    account = store.update_profile(user.username, photo=name)
    if old:
        (folder / old).unlink(missing_ok=True)
    return _user_of(account)


@router.delete("/auth/me/photo", response_model=User)
def remove_photo(
    user: User = Depends(current_user), store: AccountStore = Depends(get_account_store)
) -> User:
    old = store.photo_name(user.username)
    account = store.update_profile(user.username, photo=None)
    if old:
        (photos_dir() / old).unlink(missing_ok=True)
    return _user_of(account)


@router.get("/users/{username}/photo")
def user_photo(
    username: str,
    _: User = Depends(current_user),
    store: AccountStore = Depends(get_account_store),
) -> FileResponse:
    name = store.photo_name(username)
    path = photos_dir() / name if name else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="pas de photo")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/auth/me/password", status_code=204)
def change_password(
    change: PasswordChange,
    user: User = Depends(current_user),
    store: AccountStore = Depends(get_account_store),
) -> None:
    try:
        store.change_password(user.username, change.old_password, change.new_password)
    except AccountError as error:
        raise _refuse(error) from error
    store.audit(user.username, "compte", "mot de passe changé", user.username)


# ---------- password reset ----------


class ResetRequest(BaseModel):
    email: str = Field(max_length=254)


class ResetConfirm(BaseModel):
    token: str = Field(max_length=128)
    password: str = Field(max_length=256)


def reset_link(token: str) -> str:
    return f"{public_url()}/reinitialiser?jeton={token}"


def _send_reset(store: AccountStore, account, token: str) -> None:
    subject, plain, html = reset_email(
        account.name, reset_link(token), int(RESET_VALIDITY.total_seconds() // 60)
    )
    send_email(account.email, subject, plain, html)


@router.post("/auth/password-reset", status_code=202)
def password_reset(
    request: ResetRequest, store: AccountStore = Depends(get_account_store)
) -> dict[str, str]:
    """Same answer whether the address exists or not (no account enumeration)."""
    if not mail_configured():
        raise HTTPException(
            status_code=503,
            detail="l'envoi d'e-mails n'est pas configuré sur ce serveur : "
            "demandez à un administrateur de la plateforme",
        )
    account = store.find_by_email(request.email)
    if account is not None and account.status == "active" and account.email:
        token = store.create_reset_token(account.username)
        try:
            _send_reset(store, account, token)
        except Exception as error:  # SMTP down: say it, without telling if the account exists
            raise HTTPException(
                status_code=502, detail="le serveur d'e-mails n'a pas accepté le message"
            ) from error
        store.audit(account.username, "compte", "lien de réinitialisation envoyé", account.username)
    return {"detail": "si un compte actif existe pour cette adresse, un lien vient d'être envoyé"}


@router.post("/auth/password-reset/confirm", status_code=204)
def password_reset_confirm(
    confirm: ResetConfirm, store: AccountStore = Depends(get_account_store)
) -> None:
    try:
        account = store.reset_password(confirm.token, confirm.password)
    except AccountError as error:
        raise _refuse(error) from error
    store.audit(account.username, "compte", "mot de passe réinitialisé", account.username)


class ResetLink(BaseModel):
    link: str
    expires_in_min: int
    emailed: bool


@router.post("/users/{username}/reset-link", response_model=ResetLink)
def admin_reset_link(
    username: str,
    admin: User = Depends(admin_user),
    store: AccountStore = Depends(get_account_store),
) -> ResetLink:
    account = store.get(username)
    if account is None:
        raise HTTPException(status_code=404, detail="compte introuvable")
    token = store.create_reset_token(username)
    emailed = False
    if mail_configured() and account.email:
        try:
            _send_reset(store, account, token)
            emailed = True
        except Exception:
            emailed = False
    store.audit(admin.username, "compte", "lien de réinitialisation créé", username)
    return ResetLink(
        link=reset_link(token),
        expires_in_min=int(RESET_VALIDITY.total_seconds() // 60),
        emailed=emailed,
    )


class UserCard(User):
    decisions: int
    confirmed: int
    dismissed: int
    last_decision_at: datetime | None = None


@router.get("/users/{username}/card", response_model=UserCard)
def user_card(
    username: str,
    _: User = Depends(admin_user),
    store: AccountStore = Depends(get_account_store),
    service: AlertService = Depends(get_alert_service),
) -> UserCard:
    account = store.get(username)
    if account is None:
        raise HTTPException(status_code=404, detail="compte introuvable")
    mine = [d for d in service.decision_log() if d.get("operator") == username]
    times = [d["decided_at"] for d in mine if d.get("decided_at")]
    return UserCard(
        **_user_of(account).model_dump(),
        decisions=len(mine),
        confirmed=sum(1 for d in mine if d["decision"] == "CONFIRM"),
        dismissed=sum(1 for d in mine if d["decision"] == "DISMISS"),
        last_decision_at=max(times) if times else None,
    )


# ---------- audit ----------


class AuditItem(BaseModel):
    at: datetime
    actor: str
    category: str
    action: str
    target: str | None = None
    detail: str | None = None


@router.get("/audit", response_model=list[AuditItem])
def audit(
    _: User = Depends(admin_user), store: AccountStore = Depends(get_account_store)
) -> list[AuditItem]:
    return [AuditItem.model_validate(e, from_attributes=True) for e in store.audit_log()]


# ---------- system health ----------

_display_latencies: deque[tuple[float, float]] = deque(maxlen=500)  # (time, latency ms)


class DisplayReport(BaseModel):
    alert_id: UUID
    displayed_at_ms: float


@router.post("/metrics/display", status_code=204)
def report_display(
    report: DisplayReport,
    _: User = Depends(current_user),
    service: AlertService = Depends(get_alert_service),
) -> None:
    """A dashboard reports when it painted a new alert; latency = paint - reception.

    Both clocks are those of the same machine in the demo; on separate machines the latency
    includes their clock offset (documented on the health page).
    """
    received = service.received_at.get(report.alert_id) if hasattr(service, "received_at") else None
    if received is None:
        return
    latency = report.displayed_at_ms - received.timestamp() * 1000
    if 0 <= latency < 600_000:
        _display_latencies.append((time.time(), latency))


def read_worker_status(path: Path | None) -> dict:
    """Degraded cameras written by the replay worker (`--status-file`, PR #38): one entry per
    camera in degraded mode, `{"mode", "reason", "message", "since"}`. The file is read as it
    is; nothing is made up when it is missing or unreadable."""
    if path is None:
        return {"configured": False, "file": None, "present": False, "cameras": []}
    out = {"configured": True, "file": str(path), "present": path.is_file(), "cameras": []}
    if not out["present"]:
        return out
    out["updated_at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        out["error"] = f"unreadable: {exc.__class__.__name__}"
        return out
    if not isinstance(data, dict):
        out["error"] = "unexpected format: an object per camera is expected"
        return out
    out["cameras"] = [
        {
            "camera_id": str(camera),
            "mode": str(entry.get("mode", "")),
            "reason": str(entry.get("reason", "")),
            "message": str(entry.get("message", "")),
            "since": entry.get("since"),
        }
        for camera, entry in sorted(data.items())
        if isinstance(entry, dict)
    ]
    return out


def worker_status_path() -> Path | None:
    value = os.getenv("WORKER_STATUS_FILE", "").strip()
    return Path(value) if value else None


class Health(BaseModel):
    uptime_s: float
    started_at: datetime
    websocket_alert_clients: int
    websocket_platform_clients: int
    alerts_total: int
    alerts_last_hour: int
    alerts_per_hour: list[dict]
    display_latency_ms: dict | None
    pending: int
    worker_status: dict


@router.get("/health/system", response_model=Health)
def system_health(
    _: User = Depends(admin_user), service: AlertService = Depends(get_alert_service)
) -> Health:
    now = datetime.now(UTC)
    received = list(getattr(service, "received_at", {}).values())
    hours = []
    for back in range(23, -1, -1):
        start = (now - timedelta(hours=back)).replace(minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=1)
        hours.append({"hour": start, "count": sum(1 for r in received if start <= r < end)})
    latencies = [value for _, value in _display_latencies]
    stats = (
        {
            "count": len(latencies),
            "median": round(median(latencies), 1),
            "max": round(max(latencies), 1),
            "last": round(latencies[-1], 1),
        }
        if latencies
        else None
    )
    alerts = service.list()
    return Health(
        uptime_s=round(time.time() - STARTED_AT, 1),
        started_at=datetime.fromtimestamp(STARTED_AT, UTC),
        websocket_alert_clients=len(broadcaster._clients),
        websocket_platform_clients=len(channel.clients),
        alerts_total=len(alerts),
        alerts_last_hour=sum(1 for r in received if r >= now - timedelta(hours=1)),
        alerts_per_hour=hours,
        display_latency_ms=stats,
        pending=sum(1 for a in alerts if a.status == AlertStatus.PENDING_CONFIRMATION),
        worker_status=read_worker_status(worker_status_path()),
    )


# ---------- threshold lab ----------

LAB_FILES = {
    "curve": "processed/frame_detection/figlib_delay_fa_curve_2of5.csv",
    "pr": "processed/frame_detection/figlib_pr_curve_2of5.csv",
    "selection": "processed/frame_detection/persistence_selection.json",
    "hn": "interim/frame_detection/hn_ia/eval_hn.json",
}


def _read_csv(path: Path) -> list[dict[str, float]]:
    with path.open(encoding="utf-8") as handle:
        return [{k: float(v) for k, v in row.items() if v != ""} for row in csv.DictReader(handle)]


def threshold_lab(data_dir: Path) -> dict:
    """Points of the 2-of-5 rule on FIgLib test, exactly as computed (no interpolation).

    Precision and recall are given at a threshold only when the PR curve has that same
    threshold (to 4 decimals); otherwise they are left empty.
    """
    paths = {key: data_dir / rel for key, rel in LAB_FILES.items()}
    if not paths["curve"].is_file():
        raise FileNotFoundError(LAB_FILES["curve"])
    pr = (
        {round(r["threshold"], 4): r for r in _read_csv(paths["pr"])}
        if paths["pr"].is_file()
        else {}
    )
    points = []
    for row in _read_csv(paths["curve"]):
        match = pr.get(round(row["threshold"], 4))
        points.append(
            {
                "threshold": round(row["threshold"], 4),
                "false_alarms_per_camera_day": row["false_alarms_per_camera_day"],
                "median_delay_min": row.get("median_delay_min"),
                "detection_rate": row.get("detection_rate"),
                "precision": match["precision"] if match else None,
                "recall": match["recall"] if match else None,
            }
        )
    points.sort(key=lambda p: p["threshold"])
    selection = (
        json.loads(paths["selection"].read_text(encoding="utf-8"))
        if paths["selection"].is_file()
        else None
    )
    hn = json.loads(paths["hn"].read_text(encoding="utf-8")) if paths["hn"].is_file() else None
    return {
        "split": "FIgLib test (74 séquences) ; seuil retenu choisi sur val",
        "rule": "2 sur 5",
        "points": points,
        "retained": selection,
        "evaluations": hn,
        "sources": {k: v for k, v in LAB_FILES.items() if paths[k].is_file()},
    }


@router.get("/lab/threshold")
def lab_threshold(_: User = Depends(admin_user)) -> dict:
    try:
        return threshold_lab(get_settings().data_dir)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=f"fichier absent : {error}") from error


# ---------- triangulation and timeline ----------


def triangulation_for(alert_id: UUID, service: AlertService) -> dict:
    alert = service.get(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    cameras = _cameras_or_503()
    window_min, max_range_m, min_angle = settings()
    base = {"method": "none", "window_min": window_min, "max_range_km": max_range_m / 1000}
    camera = cameras.get(alert.camera_id)
    if camera is None:
        return {**base, "reason": "caméra absente du fichier I5"}

    def sight(a, cam):
        return sight_from_box(
            cam.camera_id, cam.lat, cam.lon, cam.heading_deg, cam.hfov_deg, cam.image_width, a.box
        )

    mine = sight(alert, camera)
    best = None
    for other in service.list():
        if other.alert_id == alert.alert_id or other.camera_id == alert.camera_id:
            continue
        gap = abs((other.t_first_detection - alert.t_first_detection).total_seconds()) / 60
        other_camera = cameras.get(other.camera_id)
        if gap > window_min or other_camera is None:
            continue
        result = triangulate(mine, sight(other, other_camera), max_range_m, min_angle)
        if result and (best is None or result.semi_major_m < best[0].semi_major_m):
            best = (result, other, gap)
    if best is None:
        return {
            **base,
            "reason": f"aucune alerte d'une autre caméra à moins de {window_min:g} min "
            "dont la ligne de visée croise celle-ci",
            "azimuth_deg": round(mine.azimuth_deg, 2),
            "sigma_deg": round(mine.sigma_deg, 2),
        }
    result, other, gap = best
    return {
        **base,
        "method": "triangulation",
        "lat": round(result.lat, 6),
        "lon": round(result.lon, 6),
        "semi_major_m": round(result.semi_major_m),
        "semi_minor_m": round(result.semi_minor_m),
        "orientation_deg": round(result.orientation_deg, 1),
        "angle_between_deg": round(result.angle_between_deg, 1),
        "ranges_m": [round(r) for r in result.ranges_m],
        "with_alert": str(other.alert_id),
        "with_camera": other.camera_id,
        "gap_min": round(gap, 2),
        "azimuth_deg": round(mine.azimuth_deg, 2),
        "sigma_deg": round(mine.sigma_deg, 2),
        "polygon": ellipse_polygon(result),
    }


@router.get("/alerts/{alert_id}/triangulation")
def alert_triangulation(alert_id: UUID, service: AlertService = Depends(get_alert_service)) -> dict:
    return triangulation_for(alert_id, service)


@router.get("/alerts-timeline")
def alerts_timeline(
    _: User = Depends(current_user), service: AlertService = Depends(get_alert_service)
) -> list[dict]:
    received = getattr(service, "received_at", {})
    decided = getattr(service, "decided_at", {})
    out = []
    for alert in service.list():
        out.append(
            {
                "alert_id": str(alert.alert_id),
                "camera_id": alert.camera_id,
                "status": alert.status.value,
                "t_first_detection": alert.t_first_detection,
                "received_at": received.get(alert.alert_id),
                "decided_at": decided.get(alert.alert_id),
            }
        )
    return sorted(out, key=lambda e: str(e["received_at"] or e["t_first_detection"]))


# ---------- field missions ----------

MISSION_LABELS = {
    "created": "créée",
    "en_route": "en route",
    "on_site": "sur place",
    "contained": "maîtrisé",
}


class MissionOut(BaseModel):
    id: int
    alert_id: str
    status: str
    created_by: str
    created_at: datetime
    expires_at: datetime
    updated_at: datetime
    history: list[dict]


class MissionCreated(BaseModel):
    token: str
    path: str
    url: str
    mission: MissionOut


class FieldStatus(BaseModel):
    status: Literal["en_route", "on_site", "contained"]
    by: str = Field(default="équipe terrain", max_length=60)


def _mission_out(mission) -> MissionOut:
    return MissionOut.model_validate(mission, from_attributes=True)


@router.post("/alerts/{alert_id}/mission", response_model=MissionCreated, status_code=201)
async def create_mission(
    alert_id: UUID,
    user: User = Depends(current_user),
    store: AccountStore = Depends(get_account_store),
    service: AlertService = Depends(get_alert_service),
) -> MissionCreated:
    alert = service.get(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    if alert.status != AlertStatus.CONFIRMED:
        raise HTTPException(status_code=409, detail="une mission suit une alerte confirmée")
    token, mission = store.create_mission(str(alert_id), user.username)
    store.audit(user.username, "mission", "mission terrain créée", str(alert_id))
    out = _mission_out(mission)
    await channel.send({"type": "mission", "mission": out.model_dump()})
    return MissionCreated(
        token=token, path=f"/terrain/{token}", url=f"{public_url()}/terrain/{token}", mission=out
    )


@router.get("/missions", response_model=list[MissionOut])
def list_missions(
    _: User = Depends(current_user), store: AccountStore = Depends(get_account_store)
) -> list[MissionOut]:
    return [_mission_out(m) for m in store.missions()]


@router.get("/field/{token}")
def field_view(
    token: str,
    store: AccountStore = Depends(get_account_store),
    service: AlertService = Depends(get_alert_service),
) -> dict:
    mission = store.mission_by_token(token)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission introuvable ou lien expiré")
    alert = service.get(UUID(mission.alert_id))
    camera = _cameras_or_503().get(alert.camera_id) if alert else None
    return {
        "mission": _mission_out(mission).model_dump(),
        "alert": alert.model_dump(mode="json") if alert else None,
        "camera": camera.model_dump(mode="json") if camera else None,
    }


@router.post("/field/{token}/status", response_model=MissionOut)
async def field_status(
    token: str, update: FieldStatus, store: AccountStore = Depends(get_account_store)
) -> MissionOut:
    try:
        mission = store.update_mission(token, update.status, update.by)
    except AccountError as error:
        raise _refuse(error) from error
    store.audit(
        update.by, "mission", f"mission : {MISSION_LABELS[update.status]}", mission.alert_id
    )
    out = _mission_out(mission)
    await channel.send({"type": "mission", "mission": out.model_dump()})
    return out
