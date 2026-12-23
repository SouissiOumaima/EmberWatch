"""Streaming detector and the replay worker end to end, on tiny fake models (needs torch, timm)."""

import json
from datetime import UTC, datetime, timedelta

import jsonschema
import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")

from backend.app.workers import inference_worker  # noqa: E402
from emberwatch.temporal_detection.models.baseline import TileClassifier  # noqa: E402
from emberwatch.temporal_detection.models.st_model import build_st_model  # noqa: E402
from emberwatch.temporal_detection.online import StreamingDetector  # noqa: E402

T0 = datetime(2019, 6, 10, 19, 0, tzinfo=UTC)


@pytest.fixture
def checkpoints(tmp_path):
    torch.manual_seed(0)
    encoder = TileClassifier("resnet18", pretrained=False)
    enc = tmp_path / "baseline.pt"
    torch.save(
        {
            "state_dict": encoder.state_dict(),
            "settings": {"backbone": "resnet18", "pooling": "max", "tile_size": 32, "overlap": 0},
        },
        enc,
    )
    settings = {
        "n_frames": 3,
        "temporal": "lstm",
        "spatial": "transformer",
        "hidden": 16,
        "layers": 1,
        "embedding_size": 512,
        "n_tiles": 6,
    }
    head = build_st_model(embedding_size=512, n_tiles=6, hidden=16, layers=1)
    m3 = tmp_path / "m3.pt"
    torch.save({"state_dict": head.state_dict(), "settings": settings}, m3)
    return enc, m3


def _frame(seed=0):
    return np.random.default_rng(seed).integers(0, 255, (64, 96, 3), dtype=np.uint8)


def test_m3_stream_and_rule(checkpoints):
    enc, m3 = checkpoints
    detector = StreamingDetector(enc, m3, threshold=0.0, device="cpu")  # every frame positive
    assert detector.n_frames == 3 and detector.model_version == "m3-lstm-transformer-t3@0.1"
    results = [detector.update("cam", _frame(i), T0 + timedelta(minutes=i)) for i in range(4)]
    assert [r.alert for r in results] == [False, True, False, False]  # 2 of 3, then latched
    assert [r.stack_size for r in results] == [1, 2, 3, 3]
    assert all(0 <= r.score <= 1 and r.tile_scores.shape == (6,) for r in results)
    assert len(detector.corners) == 6 and all(r.latency_ms > 0 for r in results)


def test_cameras_are_independent_and_never_alert_above_one(checkpoints):
    enc, m3 = checkpoints
    detector = StreamingDetector(enc, m3, threshold=1.0, device="cpu")
    for i in range(3):
        assert not detector.update("a", _frame(i), T0 + timedelta(minutes=i)).alert
    assert detector.update("b", _frame(9), T0).stack_size == 1


def test_baseline_mode_matches_the_encoder(checkpoints):
    enc, _ = checkpoints
    detector = StreamingDetector(enc, None, device="cpu")
    assert detector.n_frames == 1 and detector.model_version == "baseline-resnet18@0.1"
    frame = _frame(3)
    result = detector.update("cam", frame, T0)
    tiles = np.stack([frame[r : r + 32, c : c + 32] for r in (0, 32) for c in (0, 32, 64)])
    with torch.no_grad():
        _, logit = detector.encoder(torch.from_numpy(tiles[None]))
    assert result.score == pytest.approx(float(torch.sigmoid(logit[0])), abs=1e-5)


def test_worker_replays_and_writes_valid_alerts(checkpoints, tmp_path):
    enc, m3 = checkpoints
    root = tmp_path / "figlib"
    sequences = {"20190610_FIRE_bh-w-mobo-c": "test", "20200101_FIRE_rm-n-mobo-c": "test"}
    for sequence_id in sequences:
        folder = root / sequence_id
        folder.mkdir(parents=True)
        for offset in range(-120, 181, 60):
            (folder / f"{1_600_000_000 + offset}_{offset:+06d}.jpg").write_bytes(b"")
    splits = tmp_path / "splits.csv"
    pd.DataFrame(
        [(s, s.rsplit("_", 1)[0], s.rsplit("_", 1)[1], v) for s, v in sequences.items()],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)
    frames = inference_worker.frame_table([root], splits=splits)
    detector = StreamingDetector(enc, m3, threshold=0.0, device="cpu")
    alerts = tmp_path / "alerts.jsonl"
    report = inference_worker.run(
        detector,
        frames,
        inference_worker.AlertPublisher(dry_run=alerts),
        inference_worker.load_cameras(),
        speed=0,
        loader=lambda path: _frame(1),
        frames_root=root,
    )
    assert report["frames"] == 12 and report["latency_ms"]["p95"] > 0
    lines = [json.loads(line) for line in alerts.read_text().splitlines()]
    assert len(lines) == 2  # one alert per camera (rule latched afterwards)
    schema = json.loads(open("contracts/alert.schema.json", encoding="utf-8").read())
    for alert in lines:
        jsonschema.validate(alert, schema)
        assert (
            alert["location"]["method"] == "CAMERA_POSITION" and len(alert["evidence_frames"]) == 2
        )
        assert alert["evidence_frames"][-1].startswith(alert["sequence_id"] + "/")
    entry = report["sequences"]["20190610_FIRE_bh-w-mobo-c"]
    assert entry["false_alarms"] == 1 and entry["time_to_detection_min"] is None


def test_calibrated_rule_replaces_the_k_of_n_rule(checkpoints):
    from emberwatch.temporal_detection.alert_rule import AlertRuleConfig, HysteresisAlertRule

    enc, m3 = checkpoints
    # identity calibration, on 0.0: every frame is positive; 1 of 1 fires on the first frame
    config = AlertRuleConfig(k=1, n=1, on_probability=1e-9, off_probability=None)
    detector = StreamingDetector(enc, m3, device="cpu", rule_config=config)
    assert (detector.k, detector.n) == (1, 1)
    assert detector.threshold == pytest.approx(config.build().on_threshold)
    results = [detector.update("cam", _frame(i), T0 + timedelta(minutes=i)) for i in range(3)]
    assert [r.alert for r in results] == [True, False, False]  # then latched
    assert isinstance(detector._cameras["cam"].rule, HysteresisAlertRule)
    assert inference_worker._rule_label(detector).startswith("1 of 1, calibrated on")


@pytest.mark.parametrize("with_m3", [True, False])
def test_onnx_runtime_gives_the_pytorch_scores(checkpoints, tmp_path, with_m3):
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    from emberwatch.temporal_detection import export_onnx as ex

    enc, m3 = checkpoints
    encoder, _ = ex.load_encoder(enc)
    ex.export_encoder(encoder, tmp_path / "encoder.onnx", tile_size=32)
    head, s = ex.load_m3(m3)
    ex.export_m3(head, s["n_frames"], s["n_tiles"], s["embedding_size"], tmp_path / "m3.onnx")

    m3_path = m3 if with_m3 else None
    ref = StreamingDetector(enc, m3_path, threshold=0.5, device="cpu")
    fast = StreamingDetector(enc, m3_path, threshold=0.5, device="cpu", onnx_dir=tmp_path)
    assert fast.model_version.endswith("-onnx@0.1") and fast.encoder is None
    for i in range(4):
        t = T0 + timedelta(minutes=i * (1 + i))  # uneven time steps reach the head
        a, b = ref.update("cam", _frame(i), t), fast.update("cam", _frame(i), t)
        assert b.score == pytest.approx(a.score, abs=1e-4)
        np.testing.assert_allclose(b.tile_scores, a.tile_scores, atol=1e-4)
        assert (a.alert, a.stack_size) == (b.alert, b.stack_size)


def test_missing_onnx_graphs_give_a_clear_error(checkpoints, tmp_path):
    pytest.importorskip("onnxruntime")
    enc, m3 = checkpoints
    with pytest.raises(FileNotFoundError, match="export_onnx"):
        StreamingDetector(enc, m3, device="cpu", onnx_dir=tmp_path, onnx_int8=True)


def test_time_steps_keep_their_precision(checkpoints, monkeypatch):
    # unix times of 2019 are ~1.56e9 s: in float32 a 60 s step would become 0 or 128 s
    enc, m3 = checkpoints
    detector = StreamingDetector(enc, m3, threshold=0.5, device="cpu")
    seen = []
    forward = detector.head.forward
    monkeypatch.setattr(detector.head, "forward", lambda x, dt: seen.append(dt) or forward(x, dt))
    for i in range(3):
        detector.update("cam", _frame(i), T0 + timedelta(seconds=60 * i + 1))
    assert seen[-1].tolist() == [[60.0, 60.0]]
