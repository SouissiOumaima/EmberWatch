"""Publishing alerts to POST /alerts, against a local fake API (no deep-learning dependency)."""

import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import jsonschema
import pytest

from backend.app.workers.inference_worker import AlertPublisher, load_cameras, replay_schedule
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
    """Fake API answering with the queued status codes, recording the bodies."""
    state = {"codes": [], "bodies": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            state["bodies"].append((self.path, json.loads(body)))
            code = state["codes"].pop(0)
            self.send_response(code)
            self.end_headers()
            self.wfile.write(b'{"detail": "x"}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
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
