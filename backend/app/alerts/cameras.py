"""Camera metadata endpoints (I5).

The cameras come from the I5 file maintained by member 3 (`src/emberwatch/geolocation/
cameras.json`): a document with a `cameras` map `camera_id -> CameraMeta`. The file is only
read, never written; cameras added or edited by an administrator stay in memory.
`CAMERAS_FILE` points to another file (tests, deployment). The router is included by the
alerts router, so `backend/app/main.py` (shared) does not change.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.app.config import REPO_ROOT
from emberwatch.common.contracts import CameraMeta

DEFAULT_CAMERAS_FILE = REPO_ROOT / "src" / "emberwatch" / "geolocation" / "cameras.json"

router = APIRouter(tags=["cameras"])


class CamerasUnavailableError(RuntimeError):
    """The I5 file is missing or does not follow the format."""


def cameras_file() -> Path:
    return Path(os.getenv("CAMERAS_FILE", DEFAULT_CAMERAS_FILE))


@lru_cache(maxsize=4)
def _load(path: str, mtime_ns: int) -> dict[str, CameraMeta]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        entries = document["cameras"]
        cameras = {key: CameraMeta.model_validate(value) for key, value in entries.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise CamerasUnavailableError(f"cannot read camera metadata from {path}") from error
    for key, camera in cameras.items():
        if camera.camera_id != key:
            raise CamerasUnavailableError(f"entry {key!r} holds camera {camera.camera_id!r}")
    return dict(sorted(cameras.items()))


def load_cameras(path: Path | None = None) -> dict[str, CameraMeta]:
    """Cameras of the I5 file, by camera_id (reloaded when the file changes)."""
    path = path or cameras_file()
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError as error:
        raise CamerasUnavailableError(f"camera metadata file not found: {path}") from error
    return _load(str(path), mtime_ns)


# Cameras added or edited by an administrator from the dashboard. Kept in memory only, on top of
# the I5 file, which is never written: they are lost when the API restarts.
_edits: dict[str, CameraMeta] = {}


def set_camera(camera: CameraMeta) -> CameraMeta:
    """Add or replace one camera on top of the I5 file (memory only)."""
    _edits[camera.camera_id] = camera
    return camera


def edited_camera_ids() -> set[str]:
    return set(_edits)


def clear_camera_edits() -> None:
    _edits.clear()


def _cameras_or_503() -> dict[str, CameraMeta]:
    try:
        cameras = load_cameras()
    except CamerasUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    return dict(sorted({**cameras, **_edits}.items())) if _edits else cameras


@router.get("/cameras", response_model=list[CameraMeta])
def list_cameras(viewpoint: str | None = None) -> list[CameraMeta]:
    cameras = _cameras_or_503().values()
    return [c for c in cameras if viewpoint is None or c.viewpoint == viewpoint]


@router.get("/cameras/{camera_id}", response_model=CameraMeta)
def get_camera(camera_id: str) -> CameraMeta:
    camera = _cameras_or_503().get(camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail="camera not found")
    return camera
