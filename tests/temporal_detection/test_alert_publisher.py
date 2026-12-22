"""Publishing alerts to POST /alerts, against a local fake API (no deep-learning dependency)."""

import json
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import numpy as np
import pytest

from backend.app.workers.inference_worker import (
    AlertPublisher,
    evidence_name,
    load_cameras,
    replay_schedule,
    run,
)
from emberwatch.common.contracts import Alert
from emberwatch.temporal_detection.online import tile_box

SCHEMA = json.loads(open("contracts/alert.schema.json", encoding="utf-8").read())


def _alert() -> Alert:
    return Alert(
        camera_id="rm-n-mobo-c",
        t_first_detection=datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
        confidence=0.9,
        box=[10, 20, 30, 40],
        models={"M3": "m3-lstm-transformer-t5@0.1"},
    )


@pytest.fixture
def api():
    """Fake API answering with the queued status codes, recording the bodies.

    A queued `(code, delay_s)` answers after `delay_s` (the alert is already recorded);
    a queued `"drop"` closes the connection without any answer.
    """
    state = {"codes": [], "bodies": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            state["bodies"].append((self.path, json.loads(body)))
            code = state["codes"].pop(0)
            if code == "drop":
                self.close_connection = True
                return
            code, delay = code if isinstance(code, tuple) else (code, 0)
            time.sleep(delay)
            try:
                self.send_response(code)
                self.end_headers()
                self.wfile.write(b'{"detail": "x"}')
            except OSError:  # the client gave up waiting
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()


@pytest.mark.parametrize(
    ("code", "status"), [(201, "created"), (200, "duplicate"), (409, "conflict")]
)
def test_publish_statuses(api, code, status):
    api["codes"] = [code]
    assert AlertPublisher(api_url=api["url"]).publish(_alert()) == status
    path, body = api["bodies"][0]
    assert path == "/alerts"
    jsonschema.validate(body, SCHEMA)


def test_invalid_alert_is_not_retried(api):
    api["codes"] = [422]
    with pytest.raises(ValueError, match="422"):
        AlertPublisher(api_url=api["url"], backoff_s=0).publish(_alert())
    assert len(api["bodies"]) == 1


def test_server_error_is_retried_with_the_same_body(api):
    api["codes"] = [503, 503, 201]
    alert = _alert()
    assert AlertPublisher(api_url=api["url"], backoff_s=0).publish(alert) == "created"
    assert len(api["bodies"]) == 3
    assert {body["alert_id"] for _, body in api["bodies"]} == {str(alert.alert_id)}


def test_slow_answer_is_retried_and_seen_as_duplicate(api):
    # the API saves the alert but answers after the timeout: the retry gets 200
    api["codes"] = [(201, 1.0), 200]
    alert = _alert()
    publisher = AlertPublisher(api_url=api["url"], timeout_s=0.3, backoff_s=0)
    assert publisher.publish(alert) == "duplicate"
    assert len(api["bodies"]) == 2
    assert {body["alert_id"] for _, body in api["bodies"]} == {str(alert.alert_id)}


def test_dropped_connection_is_retried(api):
    api["codes"] = ["drop", 201]
    assert AlertPublisher(api_url=api["url"], backoff_s=0).publish(_alert()) == "created"
    assert len(api["bodies"]) == 2


def test_timeouts_until_the_last_try_raise(api):
    api["codes"] = [(201, 1.0), (200, 1.0)]
    publisher = AlertPublisher(api_url=api["url"], retries=2, timeout_s=0.2, backoff_s=0)
    with pytest.raises(TimeoutError):
        publisher.publish(_alert())


@pytest.mark.parametrize("code", [404, 405])
def test_missing_route_is_not_retried(api, code):
    api["codes"] = [code]
    with pytest.raises(RuntimeError, match="m4-taxonomy"):
        AlertPublisher(api_url=api["url"], backoff_s=0).publish(_alert())
    assert len(api["bodies"]) == 1


def test_dry_run_writes_json_lines(tmp_path):
    out = tmp_path / "alerts.jsonl"
    publisher = AlertPublisher(dry_run=out)
    assert publisher.publish(_alert()) == "dry-run"
    assert publisher.publish(_alert()) == "dry-run"
    lines = out.read_text().splitlines()
    assert len(lines) == 2
    jsonschema.validate(json.loads(lines[0]), SCHEMA)


def test_publisher_needs_one_target(tmp_path):
    with pytest.raises(ValueError):
        AlertPublisher()
    with pytest.raises(ValueError):
        AlertPublisher(api_url="http://x", dry_run=tmp_path / "a")


def test_tile_box_inverts_the_preprocessing():
    # tile at row 0 of the cropped frame starts 352 rows down the 1392-row resized frame
    assert tile_box((0, 0), 224, (1392, 1856)) == [0, 352, 224, 576]
    # 3072 x 2048 camera: x scale 3072/1856, y scale 2048/1392
    x1, y1, x2, y2 = tile_box((204, 1632), 224, (2048, 3072))
    assert (x1, x2) == (round(1632 * 3072 / 1856, 1), round(1856 * 3072 / 1856, 1))
    assert (y1, y2) == (round(556 * 2048 / 1392, 1), round(780 * 2048 / 1392, 1))


def test_cameras_json_loads():
    cameras = load_cameras()
    assert len(cameras) > 100 and cameras["rm-n-mobo-c"].camera_id == "rm-n-mobo-c"


def test_replay_schedule_starts_every_sequence_at_zero():
    import pandas as pd

    frames = pd.DataFrame(
        {
            "sequence_id": ["a", "a", "b", "b"],
            "timestamp": pd.to_datetime([1000, 1060, 5_000_000, 5_000_120], unit="s", utc=True),
        }
    )
    schedule = replay_schedule(frames)
    assert schedule["replay_s"].tolist() == [0, 0, 60, 120]
    assert schedule["sequence_id"].tolist() == ["a", "b", "a", "b"]


def test_evidence_name_is_relative_to_the_root_that_holds_the_frame():
    roots = [Path("data/part1"), Path("data/part2")]
    assert evidence_name("data/part2/seq/seq/1_0.jpg", roots) == "seq/seq/1_0.jpg"
    assert evidence_name("data/part1/a/b.jpg", roots) == "a/b.jpg"
    assert evidence_name("elsewhere/c.jpg", roots) == "c.jpg"


class _FakeDetector:
    """Raises an alert on the second frame of every camera; no deep-learning dependency."""

    corners = [(0, 0), (0, 224)]
    tile_size, n_frames, k, n = 224, 3, 2, 3
    model_version, threshold = "m3-test@0.1", 0.5

    def __init__(self):
        self.seen = {}

    def update(self, camera_id, frame, timestamp):
        count = self.seen[camera_id] = self.seen.get(camera_id, 0) + 1
        return SimpleNamespace(
            camera_id=camera_id,
            score=0.9,
            tile_scores=np.array([0.9, 0.1]),
            alert=count == 2,
            latency_ms=1.0,
        )


class _FlakyPublisher:
    """Refuses the first alert (422), then accepts the others."""

    def __init__(self):
        self.calls = 0

    def publish(self, alert):
        self.calls += 1
        if self.calls == 1:
            raise ValueError("alert rejected (422): bad box")
        return "created"


def test_replay_goes_on_after_a_rejected_alert(capsys):
    import pandas as pd

    frames = pd.DataFrame(
        {
            "sequence_id": ["s1", "s1", "s2", "s2"],
            "camera_id": ["cam-a", "cam-a", "cam-b", "cam-b"],
            "timestamp": pd.to_datetime([0, 60, 0, 60], unit="s", utc=True),
            "path": ["r1/s1/0.jpg", "r1/s1/1.jpg", "r2/s2/0.jpg", "r2/s2/1.jpg"],
            "offset_s": [-60, 0, -60, 0],
        }
    )
    publisher = _FlakyPublisher()
    report = run(
        _FakeDetector(),
        frames,
        publisher,
        cameras={},
        speed=0,
        loader=lambda path: None,
        frames_root=[Path("r1"), Path("r2")],
    )
    statuses = {sid: [a["status"] for a in e["alerts"]] for sid, e in report["sequences"].items()}
    assert statuses == {"s1": ["rejected"], "s2": ["created"]}
    assert "422" in report["sequences"]["s1"]["alerts"][0]["reason"]
    assert report["alerts_not_published"] == 1
    assert report["cameras_missing_from_cameras_json"] == ["cam-a", "cam-b"]
    assert "not in cameras.json" in capsys.readouterr().out


def test_rule_config_from_alert_rules_json(tmp_path):
    from backend.app.workers.inference_worker import load_rule_config

    rule = {"k": 2, "n": 4, "on_probability": 0.75, "off_probability": 0.55, "rearm": None,
            "calibration_a": 0.87, "calibration_b": 0.38}  # fmt: skip
    report = {"baseline": {"operating_points": {"best_f1": {"rule": rule}}}}
    path = tmp_path / "alert_rules.json"
    path.write_text(json.dumps(report))
    config = load_rule_config(path, "baseline", "best_f1")
    assert (config.k, config.n, config.off_probability) == (2, 4, 0.55)
    single = tmp_path / "rule.json"
    config.to_json(single)
    assert load_rule_config(single, "ignored", "ignored") == config
    with pytest.raises(SystemExit, match="available"):
        load_rule_config(path, "m3_t5", "best_f1")


def test_alerts_carry_the_last_frames_as_evidence():
    import pandas as pd

    sent = []

    class Keep:
        def publish(self, alert):
            sent.append(alert)
            return "created"

    class OneFrameDetector(_FakeDetector):
        n_frames = 1  # the baseline stacks a single frame

        def update(self, camera_id, frame, timestamp):
            result = super().update(camera_id, frame, timestamp)
            result.alert = self.seen[camera_id] == 6
            return result

    frames = pd.DataFrame(
        {
            "sequence_id": ["s1"] * 6,
            "camera_id": ["cam-a"] * 6,
            "timestamp": pd.to_datetime([60 * i for i in range(6)], unit="s", utc=True),
            "path": [f"r/s1/{i}.jpg" for i in range(6)],
            "offset_s": [60 * (i - 3) for i in range(6)],
        }
    )
    run(OneFrameDetector(), frames, Keep(), cameras={}, speed=0, loader=lambda p: None,
        frames_root=[Path("r")])  # fmt: skip
    assert sent[0].evidence_frames == ["s1/2.jpg", "s1/3.jpg", "s1/4.jpg", "s1/5.jpg"]


def test_alert_time_is_the_replay_by_default_or_the_frame_on_request():
    from datetime import UTC, datetime, timedelta

    import pandas as pd

    class OneFrameDetector(_FakeDetector):
        n_frames = 1

        def update(self, camera_id, frame, timestamp):
            result = super().update(camera_id, frame, timestamp)
            result.alert = self.seen[camera_id] == 6
            return result

    frames = pd.DataFrame(
        {
            "sequence_id": ["s1"] * 6,
            "camera_id": ["cam-a"] * 6,
            # 2017-07-08 20:38:43 UTC, then one frame per minute (Whittier-like)
            "timestamp": pd.to_datetime(
                [1499546323 + 60 * i for i in range(6)], unit="s", utc=True
            ),
            "path": [f"r/s1/{i}.jpg" for i in range(6)],
            "offset_s": [60 * (i - 3) for i in range(6)],
        }
    )

    class Keep:
        def __init__(self):
            self.sent = []

        def publish(self, alert):
            self.sent.append(alert)
            return "created"

    times = {}
    for mode in ("replay", "image"):
        keep = Keep()
        report = run(OneFrameDetector(), frames, keep, cameras={}, speed=0,
                     loader=lambda p: None, frames_root=[Path("r")], alert_time=mode)  # fmt: skip
        assert report["alert_time"] == mode
        times[mode] = keep.sent[0].t_first_detection
    assert abs(times["replay"] - datetime.now(UTC)) < timedelta(minutes=1)
    assert times["image"] == datetime(2017, 7, 8, 20, 43, 43, tzinfo=UTC)  # the 6th frame


def _two_camera_frames():
    import pandas as pd

    return pd.DataFrame(
        {
            "sequence_id": ["s1", "s1", "s2", "s2"],
            "camera_id": ["cam-a", "cam-a", "cam-b", "cam-b"],
            "timestamp": pd.to_datetime([0, 60, 0, 60], unit="s", utc=True),
            "path": ["r/s1/0.jpg", "r/s1/1.jpg", "r/s2/0.jpg", "r/s2/1.jpg"],
            "offset_s": [-60, 0, -60, 0],
        }
    )


def test_decision_delay_counts_the_wait_of_a_late_frame():
    class Slow(_FakeDetector):
        def update(self, camera_id, frame, timestamp):
            time.sleep(0.2)
            return super().update(camera_id, frame, timestamp)

    class Keep:
        def publish(self, alert):
            return "created"

    # 60 s of recording at speed 600: frames of t=0 due at once, frames of t=60 at 0.1 s
    # (4 frames in 0.1 s: 2400 frames per minute);
    # each takes 0.2 s, so the last one waits for the three before it
    report = run(Slow(), _two_camera_frames(), Keep(), cameras={}, speed=600,
                 loader=lambda p: None, frames_root=[Path("r")])  # fmt: skip
    assert report["cameras"] == 2
    assert report["decision_delay_ms"]["max"] >= 600
    assert report["decision_delay_ms"]["max"] > report["latency_ms"]["max"]
    assert report["decisions_over_10s"] == 0
    assert report["frames_per_minute_needed"] == pytest.approx(2400.0)
    alert = report["sequences"]["s1"]["alerts"][0]
    assert alert["processed_at_ms"] > 0 and alert["publish_ms"] >= 0
    assert report["dashboard"] is None


def test_dashboard_watch_measures_the_delay_to_the_websocket_feed():
    from websockets.sync.server import serve

    from backend.app.workers.inference_worker import DashboardWatch, _verdict

    clients = []

    def handler(ws):
        clients.append(ws)
        ws.send(json.dumps({"alert_id": "old-pending-alert"}))  # sent on connect, ignored
        for _ in ws:
            pass

    class Broadcast:
        """Like the API: every created alert is pushed to the dashboard clients."""

        def publish(self, alert):
            for ws in clients:
                ws.send(alert.model_dump_json())
            return "created"

    with serve(handler, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.socket.getsockname()[1]
        watch = DashboardWatch(f"http://127.0.0.1:{port}")
        assert watch.url == f"ws://127.0.0.1:{port}/ws/alerts"
        watch.start()
        try:
            report = run(_FakeDetector(), _two_camera_frames(), Broadcast(), cameras={},
                         speed=0, loader=lambda p: None, frames_root=[Path("r")],
                         watch=watch)  # fmt: skip
        finally:
            watch.stop()
            server.shutdown()
    dashboard = report["dashboard"]
    assert (dashboard["alerts"], dashboard["received"], dashboard["over_10s"]) == (2, 2, 0)
    assert 0 <= dashboard["delay_ms"]["max"] < 10_000
    assert all(a["dashboard_ms"] is not None for e in report["sequences"].values()
               for a in e["alerts"])  # fmt: skip
    text = _verdict(report)
    assert "Decision <= 10 s after the frame: OK" in text
    assert "Alert on the dashboard <= 10 s after its frame: OK (2/2 received" in text


def test_dashboard_watch_reports_an_unreachable_feed():
    from backend.app.workers.inference_worker import DashboardWatch

    with pytest.raises(RuntimeError, match="cannot listen"):
        DashboardWatch("http://127.0.0.1:9").start(timeout_s=5)
