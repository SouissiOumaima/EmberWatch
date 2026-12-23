"""Demo replay (lot 2.4): online k-of-n on a replayed sequence, alert built for the backend."""

import importlib.util
import json
import os
import socket
from pathlib import Path

import pandas as pd
import pytest

from backend.app.alerts import service as alert_service
from backend.app.alerts.cameras import load_cameras
from backend.app.config import get_settings
from emberwatch.common.contracts import Alert, Box, Location, LocationMethod
from emberwatch.common.persistence import KOfNAlertRule, first_alert_index
from emberwatch.frame_detection.replay import (
    build_alert,
    cached_detector,
    replay,
    sequence_frames,
    to_camera_pixels,
    to_original_pixels,
)
from emberwatch.temporal_detection.frame_sizes import load_frame_sizes

ROOT = Path(__file__).resolve().parents[2]
CAMERA = "syp-w-mobo-c"
SEQ = f"20990101_FIRE_{CAMERA}"
T0 = 4070908800  # 2099-01-01T00:00:00Z
DEMO_ENV = ("ALERTS_BACKEND", "CORS_ORIGINS", "EMBERWATCH_REQUIRE_LOGIN")


@pytest.fixture(autouse=True)
def demo_env_stays_here(monkeypatch):
    """main() sets the demo's environment in os.environ: undo it after each test, so the
    other test modules keep their own settings (EMBERWATCH_REQUIRE_LOGIN in particular)."""
    for name in DEMO_ENV:
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def frame_name(offset_s: int) -> str:
    return f"{T0 + offset_s}_{offset_s:+06d}.jpg"


def frames_df(scores: list[float], start: int = -180) -> pd.DataFrame:
    offsets = [start + 60 * i for i in range(len(scores))]
    return pd.DataFrame(
        {
            "sequence_id": SEQ,
            "fire_id": "20990101_FIRE",
            "camera_id": CAMERA,
            "path": [Path(SEQ) / frame_name(o) for o in offsets],
            "timestamp": pd.to_datetime([T0 + o for o in offsets], unit="s", utc=True),
            "offset_s": offsets,
            "label": [int(o >= 0) for o in offsets],
            "score": scores,
        }
    )


def score_detector(frames: pd.DataFrame):
    by_name = {Path(p).name: s for p, s in zip(frames["path"], frames["score"], strict=True)}

    def detect(path):
        score = by_name[Path(path).name]
        return [(Box(x1=100, y1=50, x2=140, y2=90), score)] if score > 0 else []

    return detect


SCORES = [0.0, 0.2, 0.05, 0.0, 0.3, 0.6, 0.7, 0.1]


def test_replay_fires_once_where_the_shared_rule_fires():
    frames = frames_df(SCORES)
    steps = list(replay(frames, score_detector(frames), KOfNAlertRule(2, 5, 0.15)))
    fired = [s.index for s in steps if s.fired]
    assert fired == [first_alert_index(SCORES, 2, 5, 0.15)] == [4]
    assert [s.hits for s in steps][:6] == [0, 1, 1, 1, 2, 3]


def test_replay_is_online_future_frames_do_not_change_the_past():
    a, b = frames_df(SCORES), frames_df(SCORES[:5] + [0.0, 0.0, 0.0])
    steps_a = list(replay(a, score_detector(a), KOfNAlertRule(2, 5, 0.15)))
    steps_b = list(replay(b, score_detector(b), KOfNAlertRule(2, 5, 0.15)))
    for sa, sb in zip(steps_a[:5], steps_b[:5], strict=True):
        assert (sa.score, sa.hits, sa.fired) == (sb.score, sb.hits, sb.fired)


def test_sequence_frames_starts_at_the_offset_in_time_order():
    frames = frames_df(SCORES).sample(frac=1, random_state=0)
    out = sequence_frames(frames, SEQ, start_offset=-60)
    assert out["offset_s"].tolist() == [-60, 0, 60, 120, 180, 240]
    with pytest.raises(ValueError, match="not on disk"):
        sequence_frames(frames, "other", None)


def test_boxes_go_back_to_original_pixels():
    full = to_original_pixels(Box(x1=0, y1=0, x2=1856, y2=1040), 3072, 2048)
    assert full.to_list() == pytest.approx([0, 352 * 2048 / 1392, 3072, 2048])


SEQ_4_3 = "20180728_FIRE_rm-w-mobo-c"  # demo sequence recorded at 2048 x 1536, camera now 3:2


def test_4_3_sequence_is_scaled_uniformly_onto_the_3_2_camera():
    assert load_frame_sizes()[SEQ_4_3] == (2048, 1536)
    camera = load_cameras()["rm-w-mobo-c"]
    assert (camera.image_width, camera.image_height) == (3072, 2048)
    box = Box(x1=928, y1=400, x2=960, y2=430)  # pixels of the 1856 x 1040 preprocessed frame

    out = to_camera_pixels(box, camera, (2048, 1536))

    # undo the resize per axis back to 2048 x 1536 (sky rows restored), then one scale of 1.5
    # about the image centre onto 3072 x 2048
    def expected(x, y):
        xo, yo = x * 2048 / 1856, (y + 352) * 1536 / 1392
        return 1536 + (xo - 1024) * 1.5, 1024 + (yo - 768) * 1.5

    (x1, y1), (x2, y2) = expected(928, 400), expected(960, 430)
    assert out.to_list() == pytest.approx([x1, y1, x2, y2])
    # same horizontal field of view: columns match the old per-axis stretch, rows do not
    stretched = to_original_pixels(box, 3072, 2048)
    assert out.x2 == pytest.approx(stretched.x2)
    assert out.y2 - stretched.y2 == pytest.approx(15.8, abs=0.1)  # px lower, not higher


def test_3_2_sequence_keeps_the_per_axis_mapping():
    camera = load_cameras()[CAMERA]
    box = Box(x1=100, y1=50, x2=140, y2=90)
    expected = to_original_pixels(box, 3072, 2048).to_list()
    assert to_camera_pixels(box, camera, (3072, 2048)).to_list() == pytest.approx(expected)
    assert to_camera_pixels(box, camera).to_list() == pytest.approx(expected)  # camera size


def test_alert_of_a_4_3_sequence_gives_locate_the_camera_pixels():
    frames = frames_df(SCORES).assign(sequence_id=SEQ_4_3, camera_id="rm-w-mobo-c")
    step = [
        s for s in replay(frames, score_detector(frames), KOfNAlertRule(2, 5, 0.15)) if s.fired
    ][0]
    camera = load_cameras()["rm-w-mobo-c"]
    seen = []

    def fake_locate(box, cam):
        seen.append(box)
        return Location(
            lat=cam.lat, lon=cam.lon, uncertainty_m=10000, method=LocationMethod.CAMERA_POSITION
        )

    alert = build_alert(step, [], camera, locate=fake_locate, frame_size=(2048, 1536))
    expected = to_camera_pixels(Box(x1=100, y1=50, x2=140, y2=90), camera, (2048, 1536))
    assert seen[0].to_list() == pytest.approx(expected.to_list())
    assert alert.box == pytest.approx(expected.to_list(), abs=0.1)


def test_alert_follows_the_contract_with_the_camera_and_locate():
    frames = frames_df(SCORES)
    step = [
        s for s in replay(frames, score_detector(frames), KOfNAlertRule(2, 5, 0.15)) if s.fired
    ][0]
    camera = load_cameras()[CAMERA]
    calls = []

    def fake_locate(box, cam):
        calls.append((box, cam.camera_id))
        return Location(
            lat=cam.lat, lon=cam.lon, uncertainty_m=10000, method=LocationMethod.CAMERA_POSITION
        )

    evidence = [f"{SEQ}/{frame_name(o)}" for o in (-60, 0)]
    alert = build_alert(step, evidence, camera, locate=fake_locate)
    assert isinstance(alert, Alert) and alert.status == "PENDING_CONFIRMATION"
    assert alert.camera_id == CAMERA and alert.sequence_id == SEQ
    assert alert.confidence == 0.3 and alert.evidence_frames == evidence
    assert alert.box == pytest.approx(
        to_original_pixels(Box(x1=100, y1=50, x2=140, y2=90), 3072, 2048).to_list(), abs=0.1
    )
    assert alert.t_first_detection.isoformat() == "2099-01-01T00:01:00+00:00"
    assert calls[0][1] == CAMERA and set(alert.models) == {"M2", "M5"}
    with pytest.raises(ValueError, match="I5"):
        build_alert(step, evidence, None)


def test_cached_detector_reads_the_boxes_of_the_detection_cache(tmp_path):
    cache = tmp_path / "cache.csv"
    pd.DataFrame(
        {
            "sequence_id": [SEQ],
            "frame": [frame_name(0)],
            "boxes": [json.dumps([[1, 2, 30, 40, 0.5]])],
        }
    ).to_csv(cache, index=False)
    detect = cached_detector(cache)
    ((box, score),) = detect(Path("x") / SEQ / frame_name(0))
    assert box.to_list() == [1, 2, 30, 40] and score == 0.5
    with pytest.raises(KeyError):
        detect(Path(SEQ) / frame_name(60))


def load_script():
    spec = importlib.util.spec_from_file_location(
        "demo_replay", ROOT / "scripts" / "frame_detection" / "demo_replay.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_default_demo_sequences_are_figlib_test_sequences():
    splits = pd.read_csv(ROOT / "contracts" / "figlib_splits.csv").set_index("sequence_id")["split"]
    assert {splits[s] for s in load_script().DEMO_SEQUENCES} == {"test"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_demo_end_to_end_publishes_the_alert(tmp_path, monkeypatch):
    frames = frames_df(SCORES)
    root = tmp_path / "figlib"
    (root / SEQ).mkdir(parents=True)
    rows = []
    for path, score in zip(frames["path"], frames["score"], strict=True):
        (root / path).write_bytes(b"")  # never decoded in cached mode
        boxes = [[100, 50, 140, 90, score]] if score > 0 else []
        rows.append({"sequence_id": SEQ, "frame": Path(path).name, "boxes": json.dumps(boxes)})
    pd.DataFrame(rows).to_csv(tmp_path / "cache.csv", index=False)
    pd.DataFrame(
        [{"sequence_id": SEQ, "fire_id": "20990101_FIRE", "camera_id": CAMERA, "split": "test"}]
    ).to_csv(tmp_path / "splits.csv", index=False)
    (tmp_path / "sel.json").write_text(json.dumps({"k": 2, "n": 5, "threshold": 0.15}))
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    get_settings.cache_clear()
    monkeypatch.setattr(alert_service, "_service", None)
    code = load_script().main(
        [
            "--sequence", SEQ, "--root", str(root), "--splits", str(tmp_path / "splits.csv"),
            "--selection", str(tmp_path / "sel.json"), "--cached", str(tmp_path / "cache.csv"),
            "--fps", "1000", "--start-offset", "-180", "--after-alert", "1",
            "--port", str(free_port()), "--evidence-port", str(free_port()),
            "--exit-when-done", "--log", str(tmp_path / "run.json"),
        ]
    )  # fmt: skip
    get_settings.cache_clear()
    assert code == 0
    (alert,) = alert_service._service.list()
    assert alert.sequence_id == SEQ and alert.location is not None
    run = json.loads((tmp_path / "run.json").read_text())["runs"][0]
    assert (
        run["alert_offset_s"] == 60
        and run["frames"] == 6
        and run["alert_id"] == str(alert.alert_id)
    )


def test_dated_calibration_applies_only_to_its_sequence():
    script = load_script()
    cameras = load_cameras()
    calibrations = ROOT / "src/emberwatch/geolocation/camera_calibrations.json"
    whittier = "20170708_Whittier_syp-n-mobo-c"
    nominal = script.camera_for_sequence(cameras, "syp-n-mobo-c", whittier)
    dated = script.camera_for_sequence(cameras, "syp-n-mobo-c", whittier, calibrations)
    assert nominal is cameras["syp-n-mobo-c"]
    assert dated.heading_deg == pytest.approx(22.43) and dated.tilt_deg == pytest.approx(-10.19)
    assert dated.lat == nominal.lat and dated.hfov_deg == nominal.hfov_deg
    other = script.camera_for_sequence(
        cameras, "syp-w-mobo-c", "20180718_FIRE_syp-w-mobo-c", calibrations
    )
    assert other.heading_deg == cameras["syp-w-mobo-c"].heading_deg
    assert script.camera_for_sequence(cameras, "unknown", whittier, calibrations) is None


def test_demo_forecasts_leave_out_the_contract_example(tmp_path, monkeypatch):
    from backend.app.forecasts import service as forecasts

    example = json.loads(
        (ROOT / "contracts" / "examples" / "forecast.json").read_text(encoding="utf-8")
    )
    (tmp_path / "demo_forecast.json").write_text(
        json.dumps({**example, "forecast_id": "00000000-0000-4000-8000-000000000001"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("FORECASTS_DIR", str(tmp_path))
    monkeypatch.setattr(forecasts, "_service", None)
    fresh = load_script().demo_forecasts()
    assert [str(f.forecast_id) for f in fresh.list()] == ["00000000-0000-4000-8000-000000000001"]
    assert forecasts.get_forecast_service() is fresh


def test_demo_api_needs_a_login_to_read_or_decide(monkeypatch):
    load_script().demo_environment()
    assert os.environ["ALERTS_BACKEND"] == "memory"
    assert os.environ["EMBERWATCH_REQUIRE_LOGIN"] == "1"
    monkeypatch.setenv("EMBERWATCH_REQUIRE_LOGIN", "0")  # an explicit choice is kept
    load_script().demo_environment()
    assert os.environ["EMBERWATCH_REQUIRE_LOGIN"] == "0"
