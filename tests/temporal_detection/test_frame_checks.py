"""Frame checks of work package 1.8 and the degraded mode of the replay worker."""

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backend.app.workers.inference_worker import run
from emberwatch.temporal_detection.frame_checks import (
    FrameCheckConfig,
    FrameGuard,
    small_grey,
    view_shift,
)

H, W, STEP = 260, 464, 4
CONFIG = FrameCheckConfig(step=STEP, shape=(H, W), max_shift_px=16)
T0 = datetime(2020, 6, 1, 18, 0, tzinfo=UTC)


def _landscape(seed=0):
    """Smooth random relief with grey levels 40-200, like a hillside in daylight."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(size=(H, W))
    freq = np.fft.fftfreq(H)[:, None] ** 2 + np.fft.fftfreq(W)[None, :] ** 2
    relief = np.real(np.fft.ifft2(np.fft.fft2(noise) / (1 + freq * 2.5e3)))
    relief = (relief - relief.min()) / (relief.max() - relief.min()) * 160 + 40
    return np.repeat(relief[:, :, None], 3, axis=2).astype(np.uint8)


def _pan(image, pixels):
    """The camera turned: the view slides left, the new edge repeats the last column."""
    return np.concatenate([image[:, pixels:], np.repeat(image[:, -1:], pixels, axis=1)], axis=1)


@pytest.mark.parametrize("pixels", [0, 8, 16, 40, 100])
def test_view_shift_measures_a_pan(pixels):
    image = _landscape()
    dy, dx = view_shift(small_grey(image, STEP), small_grey(_pan(image, pixels), STEP))
    assert abs(dx * STEP - pixels) <= 2 and abs(dy * STEP) <= 1


def test_view_shift_ignores_brightness_and_noise():
    image = _landscape()
    brighter = np.clip(image * 1.3 + 15, 0, 255).astype(np.uint8)
    noisy = np.clip(image + np.random.default_rng(1).normal(0, 8, image.shape), 0, 255)
    for other in (brighter, noisy.astype(np.uint8)):
        dy, dx = view_shift(small_grey(image, STEP), small_grey(other, STEP))
        assert abs(dx) * STEP < 2 and abs(dy) * STEP < 2


def test_guard_statuses():
    guard, image = FrameGuard(CONFIG), _landscape()
    minute = timedelta(minutes=1)
    checks = [
        guard.check("c", image, T0),
        guard.check("c", image, T0 + minute),
        guard.check("c", None, T0 + 2 * minute),
        guard.check("c", image[:100], T0 + 3 * minute),
        guard.check("c", (image * 0.08).astype(np.uint8), T0 + 4 * minute),
        guard.check("c", np.full_like(image, 128), T0 + 5 * minute),
        guard.check("c", _pan(image, 60), T0 + 6 * minute),
        guard.check("c", _pan(image, 60), T0 + 7 * minute),
        guard.check("c", _pan(image, 60), T0 + 30 * minute),
    ]
    statuses = [c.status for c in checks]
    assert statuses == ["ok", "ok", "missing", "invalid", "dark", "flat", "moved", "ok", "gap"]
    assert [c.usable for c in checks] == [True, True, False, False, False, False, True, True, True]
    assert [c.reset for c in checks] == [False] * 6 + [True, False, True]
    assert checks[6].shift_px == pytest.approx(60, abs=3)
    assert checks[8].gap_s == 23 * 60


def test_dark_and_uniform_frames_do_not_replace_the_reference_view():
    # after a night, the view is compared with the last daylight frame, not the dark ones
    guard, image = FrameGuard(CONFIG), _landscape()
    guard.check("c", image, T0)
    for minute in range(1, 5):
        assert guard.check("c", (image * 0.05).astype(np.uint8), T0 + timedelta(minutes=minute))
    assert guard.check("c", image, T0 + timedelta(minutes=5)).status == "ok"


class _Detector:
    """Alerts on every scored frame from the second one of a camera; records the resets."""

    corners = [(0, 0)]
    tile_size, n_frames, k, n = 224, 2, 1, 1
    model_version, threshold = "m3-test@0.1", 0.5

    def __init__(self, seconds=0.0):
        self.seconds, self.seen, self.resets, self.scored = seconds, {}, [], []

    def reset(self, camera_id):
        self.resets.append(camera_id)
        self.seen.pop(camera_id, None)

    def update(self, camera_id, frame, timestamp):
        time.sleep(self.seconds)
        self.scored.append(timestamp)
        count = self.seen[camera_id] = self.seen.get(camera_id, 0) + 1
        return SimpleNamespace(
            camera_id=camera_id, score=0.9, tile_scores=np.array([0.9]), alert=count == 2,
            latency_ms=1.0,
        )  # fmt: skip


class _Keep:
    def __init__(self):
        self.alerts = []

    def publish(self, alert):
        self.alerts.append(alert)
        return "created"


def _sequence(minutes, camera="cam-a"):
    stamps = [T0 + timedelta(minutes=m) for m in minutes]
    return pd.DataFrame(
        {
            "sequence_id": "s1",
            "camera_id": camera,
            "timestamp": pd.to_datetime(stamps, utc=True),
            "path": [f"r/s1/{m}.jpg" for m in minutes],
            "offset_s": [(m - 10) * 60 for m in minutes],
        }
    )


def test_replay_survives_every_fault_and_signals_the_degraded_mode(tmp_path, capsys):
    image, dark = _landscape(), (_landscape() * 0.06).astype(np.uint8)
    faults = {
        2: "unreadable",
        3: dark,
        4: dark,
        5: np.full_like(image, 120),
        9: _pan(image, 60),
        10: _pan(image, 60),
        11: _pan(image, 60),
        12: _pan(image, 60),
        30: _pan(image, 60),
        31: _pan(image, 60),
        32: _pan(image, 60),
    }

    def loader(path):
        minute = int(Path(path).stem)
        fault = faults.get(minute, image)
        if isinstance(fault, str):
            raise OSError("corrupt JPEG")
        return fault

    detector, publisher = _Detector(), _Keep()
    status_file = tmp_path / "camera_status.json"
    minutes = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 30, 31, 32]
    report = run(detector, _sequence(minutes), publisher, cameras={}, speed=0, loader=loader,
                 frames_root=[Path("r")], guard=FrameGuard(CONFIG),
                 status_file=status_file)  # fmt: skip
    entry = report["sequences"]["s1"]
    assert entry["statuses"] == {"ok": 10, "missing": 1, "dark": 2, "flat": 1, "moved": 1, "gap": 1}
    assert entry["unreadable"] == ["OSError: corrupt JPEG"]
    assert report["frames"] == 12 and report["frames_received"] == 16
    assert detector.resets == ["cam-a", "cam-a"]  # the moved view and the 18-minute gap
    assert [(p["reason"], p["from_offset_s"], p["to_offset_s"]) for p in entry["degraded"]] == [
        ("missing", -480, -420),
        ("dark", -420, -300),
        ("flat", -300, -240),
        ("moved", -60, 0),  # back to normal once the stack of 2 frames is full again
        ("gap", 1200, 1260),
    ]
    out = capsys.readouterr().out
    assert "DEGRADED cam-a: frame too dark (night): detection suspended (-7 min)" in out
    assert "DEGRADED cam-a: camera view moved: history reset, bearing to check (-1 min)" in out
    assert out.count("RECOVERED cam-a") == 3  # missing, dark and flat follow each other
    # a reset restarts the alert rule: an alert at the second frame after each reset
    assert [a["offset_s"] for a in entry["alerts"]] == [-540, 0, 1260]
    assert json.loads(status_file.read_text(encoding="utf-8")) == {}  # all recovered


def test_status_file_lists_the_cameras_still_degraded(tmp_path):
    dark = (_landscape() * 0.06).astype(np.uint8)
    status_file = tmp_path / "status.json"
    report = run(_Detector(), _sequence([0, 1, 2]), _Keep(), cameras={}, speed=0,
                 loader=lambda p: dark, frames_root=[Path("r")], guard=FrameGuard(CONFIG),
                 status_file=status_file)  # fmt: skip
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["cam-a"]["reason"] == "dark" and status["cam-a"]["mode"] == "degraded"
    assert report["sequences"]["s1"]["degraded"][0]["to_offset_s"] is None
    assert report["sequences"]["s1"]["alerts"] == []


def test_a_late_worker_skips_older_frames_and_keeps_its_delay_bounded():
    # 4 cameras, a frame every minute replayed at 800x (53 frames per second needed), each
    # taking 0.03 s (33 per second): the worker must skip about a third of the frames
    frames = pd.concat(
        [_sequence(range(30), f"cam-{i}").assign(sequence_id=f"s{i}") for i in range(4)],
        ignore_index=True,
    )
    image = _landscape()
    order = []

    class Traced(_Detector):
        def update(self, camera_id, frame, timestamp):
            order.append((camera_id, timestamp))
            return super().update(camera_id, frame, timestamp)

    report = run(Traced(seconds=0.03), frames, _Keep(), cameras={}, speed=800,
                 loader=lambda p: image, frames_root=[Path("r")], max_lag_s=0.1)  # fmt: skip
    late = report["statuses"].get("late", 0)
    assert late > 10
    assert report["frames"] + late == 120
    assert report["decision_delay_ms"]["max"] < 600  # lag limit + about one round
    # never two frames of the same camera skipped in a row: at most 2 minutes unwatched
    for i in range(4):
        scored = sorted(t for c, t in order if c == f"cam-{i}")
        steps = [(b - a).total_seconds() for a, b in zip(scored, scored[1:], strict=False)]
        assert max(steps) <= 120, (i, steps)
        assert len(scored) >= 15
    # one degraded period per camera while the overload lasts, not one per skipped frame
    periods = [len(e["degraded"]) for e in report["sequences"].values()]
    assert report["degraded_periods"] == sum(periods) <= 8, periods


def test_robustness_test_end_to_end(tmp_path, monkeypatch):
    """Five scenarios on two synthetic sequences: no crash, every fault signalled."""
    pytest.importorskip("cv2")  # JPEG frames on disk (not installed in the CI)
    from backend.app.workers import robustness_test as rt
    from emberwatch.temporal_detection.data.figlib import encode_frame
    from emberwatch.temporal_detection.data.sequences import frame_table

    rng = np.random.default_rng(3)
    noise = rng.normal(size=(1040, 1856))
    freq = np.fft.fftfreq(1040)[:, None] ** 2 + np.fft.fftfreq(1856)[None, :] ** 2
    relief = np.real(np.fft.ifft2(np.fft.fft2(noise) / (1 + freq * 4e4)))
    relief = (relief - relief.min()) / (relief.max() - relief.min()) * 160 + 40
    image = np.repeat(relief[:, :, None], 3, axis=2).astype(np.uint8)
    data = encode_frame(image, quality=90)
    rows = []
    for sequence in ("20200101_FIRE_aa-n-mobo-c", "20200102_FIRE_bb-s-mobo-c"):
        folder = tmp_path / "frames" / sequence
        folder.mkdir(parents=True)
        for minute in range(-30, 11):
            stamp = 1_577_880_000 + (minute + 30) * 60
            (folder / f"{stamp}_{minute * 60:+06d}.jpg").write_bytes(data)
        rows.append({"sequence_id": sequence, "fire_id": sequence[:13],
                     "camera_id": sequence[14:], "split": "test"})  # fmt: skip
    splits = tmp_path / "splits.csv"
    pd.DataFrame(rows).to_csv(splits, index=False)
    frames = frame_table([tmp_path / "frames"], splits=splits)
    assert len(frames) == 82

    class Scored(_Detector):
        n_frames, n = 2, 2

        def update(self, camera_id, frame, timestamp):  # alerts from ignition on
            result = super().update(camera_id, frame, timestamp)
            result.alert = timestamp >= T0.replace(year=2020, month=1, day=1, hour=12, minute=30)
            return result

    monkeypatch.setattr(rt, "prepare", lambda args: (Scored(), frames, "test rule"))
    (tmp_path / "no_cameras.json").write_text('{"cameras": {}}', encoding="utf-8")
    out = tmp_path / "robustness.json"
    code = rt.main([
        "--frames-root", str(tmp_path / "frames"), "--encoder", "unused.pt",
        "--splits", str(splits), "--calibrate", "--calibrate-split", "test",
        "--overload-speed", "30000", "--max-lag", "0.05", "--out", str(out),
        "--cameras-json", str(tmp_path / "no_cameras.json"),
    ])  # fmt: skip
    assert code == 0
    results = json.loads(out.read_text(encoding="utf-8"))
    calibration = results["calibration"]
    assert calibration["frames"] == 82 and calibration["flagged"] == {}
    by_name = {r["scenario"]: r for r in results["scenarios"]}
    assert list(by_name) == list(rt.SCENARIOS)
    for r in by_name.values():
        assert not r["crashed"] and r["all_faults_signalled"], r
    for name in ("clean", "missing", "night", "rotation"):
        r = by_name[name]
        assert r["unexpected_statuses"] == {} and r["still_degraded_at_end"] == [], r
    assert by_name["clean"]["statuses"] == {"ok": 82} and by_name["clean"]["expected"] == {}
    assert by_name["missing"]["expected"]["gap"] == 2
    assert by_name["night"]["expected"] == {"dark": 30}
    assert by_name["rotation"]["expected"] == {"moved": 2}
    # 30,000 times real time: most frames are skipped, and a camera that skipped more than
    # 10 minutes of frames restarts its history (gap), as after a hole in the frames
    assert by_name["overload"]["statuses"].get("late", 0) > 0
    assert set(by_name["overload"]["unexpected_statuses"]) <= {"gap"}
