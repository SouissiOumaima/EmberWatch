"""Replay worker: replay FIgLib sequences as live cameras, detect smoke, publish alerts.

Work package 1.6. Each chosen sequence plays the role of one camera: its frames arrive in
their recorded order, spaced by their real time divided by `--speed` (60 = one minute of
recording per second). For each frame the worker runs `StreamingDetector` (encoder of the
baseline + M3 + k-of-n rule); when the rule fires it builds an `Alert` (box of the top
tile, bearing and elevation, `locate()` for the position, I2) and sends it with
`POST /alerts` (I3). It runs in its own process (or container), apart from the API.

Publishing follows the route agreed with member 2: 201 created, 200 same alert already
there (safe retry), 409 same id with other content, 422 invalid alert (a bug, not retried).
With `--dry-run FILE` the alerts are written as JSON lines instead, to work without the API.
The alert time (`t_first_detection`) is the time of the replay by default, so the operator sees
fresh alerts; with `--alert-time image` it is the time of the frame that raised the alert (the time
of the recorded fire, as in member 2's demo). The report keeps the offsets from the first visible
smoke either way.

At the end a report (JSON) gives per sequence the first alert (minutes after the first
visible smoke, or a false alarm before it) and the latency per frame (mean, p50, p95, max).
An alert the API refuses (422) or cannot receive (down after the retries) is noted in the
report as `rejected` or `failed` and the replay goes on with the other cameras.

The k-of-n rule runs here as it would live: continuously, never restarted. `evaluate.py`
restarts it at ignition to score detections and false alarms separately, so the delays and
false alarms of this report are not directly comparable with those of `metrics.json`.

Boxes are given to `locate()` in the pixels of `cameras.json`. Our frames are stored
resized, so the original size of each sequence comes from `--frame-sizes` (see
`scripts/temporal_detection/figlib_frame_sizes.py`); an old 4:3 frame is then scaled
uniformly about its centre onto the camera image (`emberwatch.geolocation.rescale_box`). A
sequence missing there is assumed to be recorded at the camera size (with a warning): its
bearing is right but the elevation, hence the DEM distance, can be off for old 4:3 sequences.

`POST /alerts` comes with the M4 taxonomy branch (`feature/m4-taxonomy`): against an API
without it the first alert gets 404/405 and is reported as `failed` with that reason.

Example (10 test cameras, one recorded minute per second):
    python -m backend.app.workers.inference_worker \\
        --frames-root data/interim/figlib_1040x1856 \\
        --encoder models/baseline_best.pt --m3 models/m3_t5_best.pt \\
        --metrics models/m3_t5_metrics.json --cameras 10 --speed 60 \\
        --api-url http://localhost:8000

Same replay with the baseline, the calibrated rule of WP 1.7 and the ONNX graphs of WP 1.9:
    python -m backend.app.workers.inference_worker \
        --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt \
        --alert-rule reports/temporal_detection/alert_rule/alert_rules.json \
        --onnx models/onnx --cameras 10 --speed 60 --api-url http://localhost:8000

10-camera load test of the specification (section 10: decision and alert on the dashboard
within 10 s, at least 10 cameras at one frame per minute). `--speed 5` replays 5 recorded
minutes per minute, i.e. 5 times the load of 10 real cameras; `--watch-dashboard` listens to
`/ws/alerts` like the dashboard and adds the delay frame processed -> alert received:
    python -m backend.app.workers.inference_worker \
        --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt \
        --alert-rule reports/temporal_detection/alert_rule/alert_rules.json \
        --onnx models/onnx --cameras 10 --speed 5 --api-url http://localhost:8000 \
        --watch-dashboard --report replay_10cam.json

Robustness (work package 1.8): every frame is checked before detection (unreadable, dark,
uniform, gap, moved view; see `emberwatch.temporal_detection.frame_checks`), and a frame more
than `--max-lag` seconds late is skipped when a newer one of the same camera is due. The
degraded mode of each camera is printed, kept in the report and written to `--status-file`.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.common.contracts import Alert, Box, CameraMeta
from emberwatch.geolocation import locate, pixel_to_bearing, pixel_to_elevation, rescale_box
from emberwatch.geolocation.calibrations import CALIBRATIONS_JSON, calibrated_camera
from emberwatch.temporal_detection.data.figlib import load_frame
from emberwatch.temporal_detection.data.sequences import frame_table
from emberwatch.temporal_detection.frame_checks import MESSAGES, FrameCheckConfig, FrameGuard
from emberwatch.temporal_detection.frame_sizes import FRAME_SIZES_CSV, load_frame_sizes

REPO_ROOT = Path(__file__).resolve().parents[3]
CAMERAS_JSON = REPO_ROOT / "src/emberwatch/geolocation/cameras.json"
MAX_ALERT_TILES = 5
# evidence frames of an alert (oldest first): at least this many, more if the model stacks more
EVIDENCE_FRAMES = 4
# (height, width) of 102 of the 123 cameras of cameras.json, used for a camera missing there
DEFAULT_IMAGE_SIZE = (2048, 3072)
# Network errors worth a retry: refused or reset connection, timeout, broken response.
# The body is the same at each try and the route is idempotent on alert_id.
RETRYABLE_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)


def load_cameras(path: str | Path = CAMERAS_JSON) -> dict[str, CameraMeta]:
    """Camera metadata (I5) by camera id."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {cid: CameraMeta.model_validate(entry) for cid, entry in data["cameras"].items()}


def camera_for_sequence(
    cameras: dict[str, CameraMeta],
    camera_id: str,
    sequence_id: str,
    calibrations: Path | None = None,
) -> CameraMeta | None:
    """Camera of an alert, with the dated calibration of its sequence when one is listed.

    `cameras.json` keeps today's heading and tilt; a camera may have been aimed differently on
    the day of a recorded sequence (Whittier 2017: heading 22.43 deg, tilt -10.19 deg instead of
    0 and 0). With `calibrations` (camera_calibrations.json, member 3), the heading and tilt of
    the entry of this sequence replace those of cameras.json. Only an entry listing this exact
    sequence is used. Without `calibrations`, or without an entry, the camera is unchanged.
    """
    camera = cameras.get(camera_id)
    if camera is None or calibrations is None:
        return camera
    return calibrated_camera(camera, sequence_id=sequence_id, path=calibrations)


def choose_sequences(frames: pd.DataFrame, n_cameras: int, split: str | None) -> list[str]:
    """First sequences of `split` (in id order) with one sequence per camera."""
    pool = frames if split is None else frames[frames["split"] == split]
    chosen, cameras = [], set()
    for sequence_id, camera_id in (
        pool[["sequence_id", "camera_id"]].drop_duplicates().itertuples(index=False)
    ):
        if camera_id not in cameras:
            chosen.append(sequence_id)
            cameras.add(camera_id)
        if len(chosen) == n_cameras:
            break
    return chosen


def replay_schedule(frames: pd.DataFrame) -> pd.DataFrame:
    """All frames of the chosen sequences in replay order.

    Sequences come from different days: each starts at replay time 0, and `replay_s` is the
    time since its first frame. Frames of all cameras are interleaved on that clock.
    """
    first = frames.groupby("sequence_id")["timestamp"].transform("min")
    schedule = frames.assign(replay_s=(frames["timestamp"] - first).dt.total_seconds())
    return schedule.sort_values(["replay_s", "sequence_id"], ignore_index=True)


def build_alert(
    result,
    camera: CameraMeta | None,
    corners: list[tuple[int, int]],
    tile_size: int,
    sequence_id: str,
    evidence: list[str],
    model_version: str,
    threshold: float,
    now: datetime | None = None,
    frame_size: tuple[int, int] | None = None,
) -> Alert:
    """Alert for the frame that raised it: top tile as box, angles and location if known.

    `frame_size` is the (width, height) of the original frames of the sequence. The resize
    of the preprocessing is undone axis by axis back to that frame (`tile_box`), then
    `rescale_box` (I2) puts the box in the pixels of the camera image (cameras.json), with one
    uniform scale. Without `frame_size` the frame is assumed to have the camera size.
    """
    from emberwatch.temporal_detection.online import tile_box

    order = np.argsort(-result.tile_scores)
    top = int(order[0])
    tiles = [int(i) for i in order[:MAX_ALERT_TILES] if result.tile_scores[i] >= threshold] or [top]
    if camera is not None:
        camera_size = (camera.image_width, camera.image_height)
    else:
        camera_size = frame_size or (DEFAULT_IMAGE_SIZE[1], DEFAULT_IMAGE_SIZE[0])
    original = frame_size or camera_size
    box = tile_box(corners[top], tile_size, (original[1], original[0]))
    if camera is not None:
        box = [round(v, 1) for v in rescale_box(box, original, camera).to_list()]
    fields: dict = {}
    if camera is not None:
        x, y = Box.from_list(box).bottom_center
        location = locate(Box.from_list(box), camera)
        fields = {
            "bearing_deg": round(
                pixel_to_bearing(x, camera.image_width, camera.heading_deg, camera.hfov_deg), 2
            ),
            "elevation_deg": round(
                pixel_to_elevation(y, camera.image_height, camera.vfov_deg, camera.tilt_deg), 2
            ),
            "location": location,
        }
    return Alert(
        camera_id=result.camera_id,
        sequence_id=sequence_id,
        t_first_detection=(now or datetime.now(UTC)).replace(microsecond=0),
        confidence=round(result.score, 4),
        box=box,
        tiles=tiles,
        evidence_frames=evidence,
        models={
            "M3": model_version,
            **({"M5": f"locate:{fields['location'].method}"} if fields else {}),
        },
        **fields,
    )


class AlertPublisher:
    """POST /alerts with safe retries, or JSON lines in a file (`dry_run`)."""

    def __init__(
        self,
        api_url: str | None = None,
        dry_run: str | Path | None = None,
        retries: int = 3,
        timeout_s: float = 10.0,
        backoff_s: float = 1.0,
    ) -> None:
        if (api_url is None) == (dry_run is None):
            raise ValueError("give exactly one of api_url and dry_run")
        self.url = f"{api_url.rstrip('/')}/alerts" if api_url else None
        self.dry_run = Path(dry_run) if dry_run else None
        self.retries, self.timeout_s, self.backoff_s = retries, timeout_s, backoff_s

    def publish(self, alert: Alert) -> str:
        """Return created, duplicate, conflict or dry-run.

        Raise ValueError on 422 (the alert breaks the contract), RuntimeError when the route
        is missing (404/405), and the last network error when the API stays unreachable.
        """
        body = alert.model_dump_json().encode("utf-8")
        if self.dry_run is not None:
            with self.dry_run.open("a", encoding="utf-8") as out:
                out.write(body.decode("utf-8") + "\n")
            return "dry-run"
        for attempt in range(1, self.retries + 1):
            request = urllib.request.Request(
                self.url, data=body, method="POST", headers={"Content-Type": "application/json"}
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                    return "created" if response.status == 201 else "duplicate"
            except urllib.error.HTTPError as error:
                if error.code == 409:  # same id, other content: never overwrite
                    return "conflict"
                if error.code == 422:  # the alert breaks the contract: fix the worker
                    raise ValueError(f"alert rejected (422): {error.read().decode()}") from None
                if error.code in (404, 405):
                    raise RuntimeError(
                        f"{self.url} answered {error.code}: this API has no POST /alerts "
                        "(it comes with feature/m4-taxonomy)"
                    ) from None
                if error.code < 500 or attempt == self.retries:
                    raise
            except RETRYABLE_ERRORS:  # timeout or lost connection: the alert may be saved
                if attempt == self.retries:
                    raise
            time.sleep(self.backoff_s * attempt)  # same body: the retry is safe
        raise RuntimeError("unreachable")


def load_rule_config(path: Path, model: str, operating_point: str):
    """Calibrated rule (WP 1.7): an `AlertRuleConfig` JSON, or `alert_rules.json` + names."""
    from emberwatch.temporal_detection.alert_rule import AlertRuleConfig

    data = json.loads(path.read_text(encoding="utf-8"))
    if "k" in data:  # a single rule
        return AlertRuleConfig(**data)
    try:
        rule = data[model]["operating_points"][operating_point]["rule"]
    except KeyError:
        points = {m: list(v["operating_points"]) for m, v in data.items()}
        raise SystemExit(
            f"no rule {model!r} / {operating_point!r} in {path}; available: {points}"
        ) from None
    return AlertRuleConfig(**rule)


def _threshold_from_metrics(path: Path, use_m3: bool) -> float:
    metrics = json.loads(path.read_text(encoding="utf-8"))
    return float(metrics["m3" if use_m3 else "baseline"]["tuned_threshold"])


def evidence_name(path: str | Path, roots: list[Path]) -> str:
    """Frame path relative to the frames root that contains it (file name if none does)."""
    path = Path(path)
    for root in roots:
        if path.is_relative_to(root):
            return path.relative_to(root).as_posix()
    return path.name


def _publish(publisher: AlertPublisher, alert: Alert) -> tuple[str, str | None]:
    """Status of the alert and the reason of a failure; never stops the replay."""
    try:
        return publisher.publish(alert), None
    except ValueError as error:  # 422: the API refused the alert
        return "rejected", str(error)
    except (RuntimeError, OSError, http.client.HTTPException) as error:
        return "failed", f"{type(error).__name__}: {error}"


class DashboardWatch:
    """Listen to the dashboard feed (`/ws/alerts`) and note when each alert arrives.

    It is a WebSocket client like the dashboard, in a background thread. The time kept is
    the first reception of each alert id (Unix ms, same clock as the worker), so the delay
    frame processed -> alert pushed to the dashboard is measured on one machine. The paint
    of the card in the browser comes on top (a few ms, measured by frontend/e2e/latency.spec.js).
    """

    def __init__(self, api_url: str) -> None:
        base = api_url.rstrip("/")
        self.url = "ws" + base[len("http") :] + "/ws/alerts" if base.startswith("http") else base
        self.received_ms: dict[str, int] = {}
        self.error: str | None = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._listen, daemon=True)

    def start(self, timeout_s: float = 10.0) -> None:
        self._thread.start()
        if not self._ready.wait(timeout_s):
            raise RuntimeError(f"no connection to {self.url} after {timeout_s} s")
        if self.error:
            raise RuntimeError(f"cannot listen to {self.url}: {self.error}")

    def _listen(self) -> None:
        try:
            from websockets.sync.client import connect

            with connect(self.url, open_timeout=10) as ws:
                self._ready.set()
                while not self._stop.is_set():
                    try:
                        message = ws.recv(timeout=0.5)
                    except TimeoutError:
                        continue
                    now_ms = round(time.time() * 1000)
                    alert_id = str(json.loads(message).get("alert_id"))
                    self.received_ms.setdefault(alert_id, now_ms)
        except Exception as error:  # noqa: BLE001 - reported, never stops the replay
            self.error = f"{type(error).__name__}: {error}"
            self._ready.set()

    def wait_for(self, alert_ids: list[str], timeout_s: float = 10.0) -> None:
        """Wait until every alert id has arrived, or `timeout_s` (the 10 s of the spec)."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline and not self.error:
            if all(a in self.received_ms for a in alert_ids):
                return
            time.sleep(0.05)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)


class CameraHealth:
    """Degraded mode of each camera: entered on any frame that is not `ok`, left after
    `warmup` clean scored frames after a reset (enough to fill the M3 stack and the alert
    rule again), after `LATE_RECOVERY` frames on time after a skipped one (an overloaded
    worker skips one frame in two: without this the mode would flicker at every frame),
    or after one clean frame otherwise."""

    LATE_RECOVERY = 5

    def __init__(self, warmup: int, status_file: Path | None = None) -> None:
        self.warmup = warmup
        self.status_file = status_file
        self.state: dict[str, dict] = {}  # camera -> {"reason", "since", "left", "start_s"}
        self.counts: dict[str, int] = {}

    def update(self, frame, status: str, entry: dict, scored: bool = False) -> None:
        entry["statuses"][status] = entry["statuses"].get(status, 0) + 1
        self.counts[status] = self.counts.get(status, 0) + 1
        camera = frame.camera_id
        current = self.state.get(camera)
        if status != "ok":
            left = {"gap": self.warmup, "moved": self.warmup, "late": self.LATE_RECOVERY}.get(
                status, 1
            )
            if current is None or current["reason"] != status:
                if current is not None:
                    self._end(camera, frame, entry)
                self.state[camera] = {
                    "reason": status,
                    "since": frame.timestamp.isoformat(),
                    "start_s": int(frame.offset_s),
                    "left": left,
                    "frames": 0,
                }
                print(f"DEGRADED {camera}: {MESSAGES[status]} ({frame.offset_s / 60:+.0f} min)")
                self._write()
            self.state[camera]["left"] = left
            self.state[camera]["frames"] += 1
            if scored:
                self.state[camera]["left"] -= 1
            return
        if current is None:
            return
        current["left"] -= 1
        if current["left"] <= 0:
            self._end(camera, frame, entry)
            print(f"RECOVERED {camera} ({frame.offset_s / 60:+.0f} min)")
            self._write()

    def _end(self, camera: str, frame, entry: dict) -> None:
        current = self.state.pop(camera)
        entry["degraded"].append(
            {
                "reason": current["reason"],
                "from_offset_s": current["start_s"],
                "to_offset_s": int(frame.offset_s),
                "frames": current["frames"],
            }
        )

    def close(self, report: dict) -> None:
        """End of the replay: periods still open are reported as open (and stay in the
        status file, which describes the cameras as the replay leaves them)."""
        self._write()
        for entry in report.values():
            current = self.state.pop(entry["camera_id"], None)
            if current is not None:
                entry["degraded"].append(
                    {
                        "reason": current["reason"],
                        "from_offset_s": current["start_s"],
                        "to_offset_s": None,
                        "frames": current["frames"],
                    }
                )

    def totals(self) -> dict[str, int]:
        return dict(sorted(self.counts.items()))

    def _write(self) -> None:
        if self.status_file is None:
            return
        status = {
            camera: {
                "mode": "degraded",
                "reason": s["reason"],
                "message": MESSAGES[s["reason"]],
                "since": s["since"],
            }  # fmt: skip
            for camera, s in self.state.items()
        }
        tmp = self.status_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(status, indent=2), encoding="utf-8")
        tmp.replace(self.status_file)


def _summary_ms(values: list[float]) -> dict:
    array = np.array(values) if values else np.zeros(1)
    return {
        "mean": round(float(array.mean()), 1),
        "p50": round(float(np.percentile(array, 50)), 1),
        "p95": round(float(np.percentile(array, 95)), 1),
        "max": round(float(array.max()), 1),
    }


def _rule_label(detector) -> str:
    config = getattr(detector, "rule_config", None)
    if config is None:
        return f"{detector.k} of {detector.n}"
    off = config.off_probability if config.off_probability is not None else config.on_probability
    return (
        f"{config.k} of {config.n}, calibrated on {config.on_probability} / off {off} "
        f"(raw on {detector.threshold:.4f})"
    )


def run(
    detector,
    frames: pd.DataFrame,
    publisher: AlertPublisher,
    cameras: dict[str, CameraMeta],
    speed: float = 60.0,
    loader=load_frame,
    frames_root: Path | list[Path] | None = None,
    frame_sizes: dict[str, tuple[int, int]] | None = None,
    watch: DashboardWatch | None = None,
    guard: FrameGuard | None = None,
    max_lag_s: float | None = None,
    status_file: Path | None = None,
    calibrations: Path | None = None,
    alert_time: str = "replay",
) -> dict:
    """Replay `frames` (from `frame_table`) through `detector`; return the report.

    `frame_sizes` maps a sequence id to the (width, height) of its original frames.

    Robustness (work package 1.8), see `emberwatch.temporal_detection.frame_checks`:
    - a frame that cannot be read never stops the replay (status `missing`);
    - with `guard`, each frame is checked first: dark, uniform or wrongly sized frames are
      not scored, and a gap or a moved view resets the history of the camera;
    - with `max_lag_s` (and `speed` > 0), a frame more than `max_lag_s` late is skipped when
      a newer frame of the same camera is already due (status `late`): the worker keeps up
      with the newest frames instead of falling further behind. Never two frames of the same
      camera in a row, so the load is shared and no camera goes unwatched (without this, the
      cameras that come last in each round were skipped again and again);
    - a camera is in degraded mode from such an event until it has scored enough clean
      frames to fill its history again. Each change is printed (DEGRADED / RECOVERED),
      kept in the report, and written to `status_file` (JSON, one entry per camera) for
      the API or the dashboard.

    Two delays are measured against the 10 s of the specification (section 10):
    - decision delay: from the time a frame is due (its replay time) to the end of its
      processing (loading, tiles, models, rule). A worker that falls behind its cameras
      shows it here, since the frame waits before it is processed;
    - dashboard delay (with `watch`): from the end of the processing of the frame that
      fires an alert to the arrival of that alert on the dashboard feed (`/ws/alerts`).
    """
    frame_sizes = frame_sizes or {}
    if frames_root is None:
        roots = []
    elif isinstance(frames_root, (str, Path)):
        roots = [Path(frames_root)]
    else:
        roots = [Path(r) for r in frames_root]
    missing = sorted(set(frames["camera_id"]) - set(cameras))
    calibrated: set[str] = set()  # sequences whose alerts used a dated calibration
    for camera_id in missing:
        print(
            f"WARNING: camera {camera_id} is not in cameras.json: its alert boxes assume "
            f"{DEFAULT_IMAGE_SIZE[1]}x{DEFAULT_IMAGE_SIZE[0]} and have no bearing or location",
            flush=True,
        )
    no_size = sorted(set(frames["sequence_id"]) - set(frame_sizes))
    if no_size:
        print(
            f"WARNING: {len(no_size)} sequence(s) without an original frame size (run "
            "scripts/temporal_detection/figlib_frame_sizes.py): their frames are assumed to "
            f"have the camera size, e.g. {no_size[0]}",
            flush=True,
        )
    schedule = replay_schedule(frames)
    schedule["next_replay_s"] = schedule.groupby("sequence_id")["replay_s"].shift(-1)
    history: dict[str, list[str]] = {}
    report: dict[str, dict] = {}
    health = CameraHealth(
        warmup=max(detector.n_frames, getattr(detector, "n", 1)), status_file=status_file
    )
    latencies, decision_delays, late_frames = [], [], 0
    just_skipped: set[str] = set()  # cameras whose last frame was skipped for lateness
    start = time.monotonic()
    for frame in schedule.itertuples(index=False):
        entry = report.setdefault(
            frame.sequence_id,
            {
                "camera_id": frame.camera_id,
                "frames": 0,
                "alerts": [],
                "max_score": 0.0,
                "statuses": {},
                "degraded": [],
            },
        )
        entry["frames"] += 1
        due = time.monotonic()
        if speed > 0:
            due = start + frame.replay_s / speed
            wait = due - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            elif wait < -1:
                late_frames += 1
            next_due = start + frame.next_replay_s / speed if frame.next_replay_s >= 0 else None
            now = time.monotonic()
            if (
                max_lag_s is not None
                and now - due > max_lag_s
                and next_due
                and next_due <= now
                and frame.camera_id not in just_skipped
            ):
                just_skipped.add(frame.camera_id)
                health.update(frame, "late", entry)
                continue
            just_skipped.discard(frame.camera_id)
        try:
            image = loader(frame.path)
        except Exception as error:  # noqa: BLE001 - absent or corrupt file: never stop
            entry.setdefault("unreadable", []).append(f"{type(error).__name__}: {error}")
            health.update(frame, "missing", entry)
            if guard is not None:
                guard.check(frame.camera_id, None, frame.timestamp.to_pydatetime())
            continue
        status = "ok"
        if guard is not None:
            check = guard.check(frame.camera_id, image, frame.timestamp.to_pydatetime())
            status = check.status
            if check.reset:
                detector.reset(frame.camera_id)
            if not check.usable:
                health.update(frame, status, entry)
                continue
        result = detector.update(frame.camera_id, image, frame.timestamp.to_pydatetime())
        health.update(frame, status, entry, scored=True)
        processed_at_ms = round(time.time() * 1000)
        decision_delays.append((time.monotonic() - due) * 1000)
        latencies.append(result.latency_ms)
        name = evidence_name(frame.path, roots)
        seen = history.setdefault(frame.sequence_id, [])
        if status in ("gap", "moved"):
            seen.clear()  # evidence from before the reset would show another view
        seen.append(name)
        entry["max_score"] = max(entry["max_score"], round(result.score, 4))
        if result.alert:
            camera = camera_for_sequence(cameras, frame.camera_id, frame.sequence_id, calibrations)
            if camera is not None and camera is not cameras.get(frame.camera_id):
                calibrated.add(frame.sequence_id)
            alert = build_alert(
                result,
                camera,
                detector.corners,
                detector.tile_size,
                frame.sequence_id,
                seen[-max(detector.n_frames, EVIDENCE_FRAMES) :],
                detector.model_version,
                detector.threshold,
                now=frame.timestamp.to_pydatetime() if alert_time == "image" else None,
                frame_size=frame_sizes.get(frame.sequence_id),
            )
            status, reason = _publish(publisher, alert)
            published = {
                "offset_s": int(frame.offset_s),
                "alert_id": str(alert.alert_id),
                "status": status,
                "processed_at_ms": processed_at_ms,
                "publish_ms": round(time.time() * 1000) - processed_at_ms,
            }
            if reason:
                published["reason"] = reason
                print(f"WARNING: alert {alert.alert_id} {status}: {reason}", flush=True)
            entry["alerts"].append(published)
            kind = "false alarm" if frame.offset_s < 0 else "detection"
            print(
                f"ALERT {frame.camera_id} ({kind}, {frame.offset_s / 60:+.0f} min after smoke): "
                f"score {result.score:.2f}, {status}",
                flush=True,
            )

    health.close(report)
    seconds = round(time.monotonic() - start, 1)
    alerts = [a for e in report.values() for a in e["alerts"]]
    dashboard = None
    if watch is not None:
        sent = [a for a in alerts if a["status"] in ("created", "duplicate")]
        watch.wait_for([a["alert_id"] for a in sent])
        delays = []
        for a in sent:
            received = watch.received_ms.get(a["alert_id"])
            a["dashboard_ms"] = None if received is None else received - a["processed_at_ms"]
            if received is not None:
                delays.append(a["dashboard_ms"])
        dashboard = {
            "alerts": len(sent),
            "received": len(delays),
            "delay_ms": _summary_ms(delays) if delays else None,
            "over_10s": sum(d > 10_000 for d in delays) + len(sent) - len(delays),
            "error": watch.error,
        }
    for entry in report.values():
        detections = [a["offset_s"] for a in entry["alerts"] if a["offset_s"] >= 0]
        entry["false_alarms"] = sum(a["offset_s"] < 0 for a in entry["alerts"])
        entry["time_to_detection_min"] = detections[0] / 60 if detections else None
    return {
        "model": detector.model_version,
        "threshold": detector.threshold,
        "rule": _rule_label(detector),
        "speed": speed,
        "cameras": len(report),
        "frames": len(latencies),
        "frames_received": len(schedule),
        "seconds": seconds,
        "frames_per_minute_needed": (
            round(float(len(latencies) / (schedule["replay_s"].max() / speed) * 60), 1)
            if speed > 0 and len(schedule) and schedule["replay_s"].max() > 0
            else None
        ),
        "latency_ms": _summary_ms(latencies),
        "decision_delay_ms": _summary_ms(decision_delays),
        "decisions_over_10s": sum(d > 10_000 for d in decision_delays),
        "statuses": health.totals(),
        "degraded_periods": sum(len(e["degraded"]) for e in report.values()),
        "dashboard": dashboard,
        "frames_late_over_1s": late_frames,
        "cameras_missing_from_cameras_json": missing,
        "dated_calibrations": sorted(calibrated),
        "alert_time": alert_time,
        "sequences_without_frame_size": no_size,
        "alerts_not_published": sum(
            a["status"] in ("rejected", "failed") for e in report.values() for a in e["alerts"]
        ),
        "sequences": report,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--frames-root", nargs="+", type=Path, required=True)
    parser.add_argument("--splits", type=Path, default=REPO_ROOT / "contracts/figlib_splits.csv")
    parser.add_argument("--split", default="test", help="Split to replay ('' for all).")
    parser.add_argument("--cameras", type=int, default=10, help="Sequences (cameras) to replay.")
    parser.add_argument("--sequences", nargs="+", help="Replay these sequences instead.")
    parser.add_argument("--encoder", type=Path, required=True, help="best.pt of the baseline.")
    parser.add_argument("--m3", type=Path, help="best.pt of M3 (baseline score without it).")
    parser.add_argument("--metrics", type=Path, help="metrics.json: threshold tuned on val.")
    parser.add_argument("--threshold", type=float, help="Overrides the tuned threshold.")
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument(
        "--alert-rule",
        type=Path,
        help="Calibrated rule of WP 1.7 (alert_rules.json, or one AlertRuleConfig JSON); "
        "replaces --threshold, --k and --n.",
    )
    parser.add_argument(
        "--rule-model",
        help="Model key in alert_rules.json (default: m3_t5 with --m3, else baseline).",
    )
    parser.add_argument("--operating-point", default="best_f1", help="e.g. fa_le_5_per_day.")
    parser.add_argument(
        "--onnx",
        type=Path,
        help="Folder of the ONNX graphs (export_onnx): run the models in ONNX Runtime.",
    )
    parser.add_argument("--int8", action="store_true", help="With --onnx: the INT8 graphs.")
    parser.add_argument("--speed", type=float, default=60.0, help="0: as fast as possible.")
    parser.add_argument("--api-url", help="Backend URL, e.g. http://localhost:8000.")
    parser.add_argument("--dry-run", type=Path, help="Write alerts as JSON lines here instead.")
    parser.add_argument(
        "--watch-dashboard",
        action="store_true",
        help="With --api-url: listen to /ws/alerts and measure the delay frame processed -> "
        "alert on the dashboard feed.",
    )
    checks = FrameCheckConfig()
    parser.add_argument(
        "--no-frame-checks", action="store_true", help="Score every frame without checks."
    )
    parser.add_argument("--dark-mean", type=float, default=checks.dark_mean)
    parser.add_argument("--flat-std", type=float, default=checks.flat_std)
    parser.add_argument("--max-gap", type=float, default=checks.max_gap_s, help="Seconds.")
    parser.add_argument("--max-shift", type=float, default=checks.max_shift_px, help="Pixels.")
    parser.add_argument(
        "--max-lag",
        type=float,
        default=10.0,
        help="Skip a frame this many seconds late if a newer one is due (0: never skip).",
    )
    parser.add_argument("--status-file", type=Path, help="JSON of the degraded cameras.")
    parser.add_argument("--cameras-json", type=Path, default=CAMERAS_JSON)
    parser.add_argument(
        "--dated-calibrations",
        nargs="?",
        type=Path,
        const=CALIBRATIONS_JSON,
        help="Apply the dated heading and tilt of camera_calibrations.json (member 3) to the "
        "alerts of the sequences it lists. Without a path: the file of the package.",
    )
    parser.add_argument(
        "--alert-time",
        choices=("replay", "image"),
        default="replay",
        help="t_first_detection of the alerts: time of the replay (default, live-like) or time "
        "of the frame that raised the alert (time of the recorded fire).",
    )
    parser.add_argument(
        "--frame-sizes",
        type=Path,
        default=FRAME_SIZES_CSV,
        help="Original frame size per sequence (figlib_frame_sizes.py).",
    )
    parser.add_argument("--report", type=Path, default=Path("replay_report.json"))
    parser.add_argument("--device", help="cpu or cuda (default: cuda if available).")
    return parser


def prepare(args) -> tuple:
    """Rule, frames of the chosen sequences and detector from the command-line arguments.

    Returns (detector, frames, rule_text); detector is None if no frame matches.
    """
    rule_config = None
    if args.alert_rule:
        model = args.rule_model or ("m3_t5" if args.m3 else "baseline")
        rule_config = load_rule_config(args.alert_rule, model, args.operating_point)
    if args.threshold is not None:
        threshold = args.threshold
    elif args.metrics:
        threshold = _threshold_from_metrics(args.metrics, use_m3=args.m3 is not None)
    else:
        threshold = 0.5
    frames = frame_table(args.frames_root, splits=args.splits)
    chosen = args.sequences or choose_sequences(frames, args.cameras, args.split or None)
    frames = frames[frames["sequence_id"].isin(chosen)]
    if frames.empty:
        return None, frames, ""
    rule_text = (
        f"calibrated rule {args.operating_point}" if rule_config else f"threshold {threshold}"
    )

    from emberwatch.temporal_detection.online import StreamingDetector

    detector = StreamingDetector(
        args.encoder,
        args.m3,
        threshold=threshold,
        k=args.k,
        n=args.n,
        device=args.device,
        rule_config=rule_config,
        onnx_dir=args.onnx,
        onnx_int8=args.int8,
    )
    return detector, frames, rule_text


def frame_guard(args) -> FrameGuard | None:
    """Frame checks from the command-line arguments (None with --no-frame-checks)."""
    if args.no_frame_checks:
        return None
    return FrameGuard(
        FrameCheckConfig(
            dark_mean=args.dark_mean,
            flat_std=args.flat_std,
            max_gap_s=args.max_gap,
            max_shift_px=args.max_shift,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.int8 and not args.onnx:
        parser.error("--int8 needs --onnx (the folder of the exported graphs)")
    if args.watch_dashboard and not args.api_url:
        parser.error("--watch-dashboard needs --api-url")
    detector, frames, rule_text = prepare(args)
    if detector is None:
        print("No frame to replay: check --frames-root and --sequences.", file=sys.stderr)
        return 1
    cameras = frames["sequence_id"].nunique()
    print(f"Replaying {cameras} cameras, {len(frames)} frames, {rule_text}", flush=True)
    publisher = AlertPublisher(api_url=args.api_url, dry_run=args.dry_run)
    watch = None
    if args.watch_dashboard:
        watch = DashboardWatch(args.api_url)
        watch.start()
        print(f"Listening to {watch.url} like the dashboard", flush=True)
    try:
        report = run(
            detector,
            frames,
            publisher,
            load_cameras(args.cameras_json),
            args.speed,
            frames_root=args.frames_root,
            frame_sizes=load_frame_sizes(args.frame_sizes),
            watch=watch,
            guard=frame_guard(args),
            max_lag_s=args.max_lag or None,
            status_file=args.status_file,
            calibrations=args.dated_calibrations,
            alert_time=args.alert_time,
        )
    finally:
        if watch is not None:
            watch.stop()
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "sequences"}, indent=1))
    print(_verdict(report))
    print(f"Report written to {args.report}")
    return 0


def _verdict(report: dict) -> str:
    """Specification checks (section 10): decision and dashboard within 10 s."""
    delay = report["decision_delay_ms"]
    lines = [
        f"{report['cameras']} cameras, {report['frames']} frames in {report['seconds']} s",
        f"Decision <= 10 s after the frame: "
        f"{'OK' if report['decisions_over_10s'] == 0 else 'NOT MET'} "
        f"(p95 {delay['p95'] / 1000:.2f} s, max {delay['max'] / 1000:.2f} s, "
        f"{report['decisions_over_10s']} frame(s) over 10 s)",
    ]
    dashboard = report.get("dashboard")
    if dashboard is not None:
        if dashboard["delay_ms"] is None:
            lines.append(f"Dashboard: no alert received ({dashboard['error'] or 'none sent'})")
        else:
            lines.append(
                f"Alert on the dashboard <= 10 s after its frame: "
                f"{'OK' if dashboard['over_10s'] == 0 else 'NOT MET'} "
                f"({dashboard['received']}/{dashboard['alerts']} received, "
                f"max {dashboard['delay_ms']['max'] / 1000:.2f} s)"
            )
    statuses = {k: v for k, v in report.get("statuses", {}).items() if k != "ok"}
    lines.append(
        f"Degraded mode: {report.get('degraded_periods', 0)} period(s)"
        + (f", frames {statuses}" if statuses else ", every frame clean")
    )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
