"""M3 head and its training on a small synthetic embedding cache (needs torch)."""

import json

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")

from emberwatch.temporal_detection.models.st_model import build_st_model  # noqa: E402
from emberwatch.temporal_detection.train_m3 import summary, train  # noqa: E402

TILES, DIM = 6, 16
SPLITS = {
    "20160604_FIRE_rm-n-mobo-c": "train",
    "20170520_FIRE_lp-s-mobo-c": "train",
    "20170613_FIRE_hp-n-mobo-c": "train",
    "20171010_FIRE_rm-e-mobo-c": "train",
    "20180504_FIRE_bh-n-mobo-c": "val",
    "20190610_FIRE_bh-w-mobo-c": "test",
}


@pytest.mark.parametrize(
    ("temporal", "spatial", "n_frames"),
    [
        ("lstm", "transformer", 3),
        ("gru", "transformer", 2),
        ("none", "none", 1),
        ("lstm", "none", 3),
    ],
)
def test_head_shapes(temporal, spatial, n_frames):
    model = build_st_model(
        embedding_size=DIM, n_tiles=TILES, hidden=32, temporal=temporal, spatial=spatial, layers=1
    )
    x = torch.randn(5, n_frames, TILES, DIM)
    tile_logits, frame_logits = model(x, torch.full((5, n_frames - 1), 60.0))
    assert tile_logits.shape == (5, TILES) and frame_logits.shape == (5,)


def test_invalid_head():
    with pytest.raises(ValueError):
        build_st_model(temporal="transformer")


@pytest.fixture
def cache(tmp_path):
    """Smoke frames carry a signal in one tile that grows with time since ignition."""
    rng = np.random.default_rng(0)
    rows, embeddings, offsets = [], [], range(-300, 301, 60)
    for sequence_id, split in SPLITS.items():
        fire_id, camera_id = sequence_id.rsplit("_", 1)
        for index, offset in enumerate(offsets):
            vector = rng.normal(0, 1, (TILES, DIM)).astype(np.float32)
            if offset >= 0:
                vector[2, :4] += 1.0 + offset / 120
            embeddings.append(vector)
            timestamp = pd.Timestamp(1_600_000_000 + offset, unit="s", tz="UTC")
            rows.append(
                (
                    len(rows),
                    sequence_id,
                    fire_id,
                    camera_id,
                    split,
                    index,
                    timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    offset,
                    int(offset >= 0),
                )
            )
    folder = tmp_path / "cache"
    folder.mkdir()
    pd.DataFrame(
        rows,
        columns=[
            "row",
            "sequence_id",
            "fire_id",
            "camera_id",
            "split",
            "frame_index",
            "timestamp",
            "offset_s",
            "label",
        ],
    ).to_csv(folder / "frames.csv", index=False)
    np.save(folder / "embeddings.npy", np.stack(embeddings).astype(np.float16))
    np.save(folder / "tile_logits.npy", rng.normal(0, 1, (len(rows), TILES)).astype(np.float16))
    (folder / "meta.json").write_text(
        json.dumps({"embedding_size": DIM, "tiles": TILES, "backbone": "resnet18"})
    )
    return folder


def test_train_writes_outputs_and_compares_with_the_baseline(cache, tmp_path):
    out = tmp_path / "m3"
    metrics = train(
        cache,
        out,
        n_frames=3,
        hidden=32,
        layers=1,
        epochs=8,
        batch_size=8,
        lr=3e-3,
        workers=0,
        noise=0.0,
        input_dropout=0.0,
    )
    for name in (
        "best.pt",
        "history.csv",
        "predictions_val.csv",
        "predictions_test.csv",
        "metrics.json",
    ):
        assert (out / name).exists()
    test = pd.read_csv(out / "predictions_test.csv")
    assert len(test) == 11 and test["model_version"].iloc[0] == "m3-lstm-transformer-t3@0.1"
    assert test["score"].between(0, 1).all()
    saved = json.loads((out / "metrics.json").read_text())
    assert set(saved) == {"settings", "best_epoch", "m3", "baseline"}
    assert set(saved["m3"]["test"]) == {"at_0.5", "tuned"}
    assert 0.05 <= saved["m3"]["tuned_threshold"] <= 0.95
    # the signal is easy: M3 must separate the frames, the random baseline must not
    assert metrics["m3"]["test"]["at_0.5"]["frame"]["auc"] > 0.9
    table = summary(metrics)
    assert len(table) == 8 and set(table["model"]) == {"baseline", "m3"}


def test_train_leaves_out_the_sequences_seen_by_the_encoder(cache, tmp_path, capsys):
    meta = json.loads((cache / "meta.json").read_text())
    seen = ["20160604_FIRE_rm-n-mobo-c", "20170520_FIRE_lp-s-mobo-c"]
    meta.update(train_half=0, train_sequences=seen)
    (cache / "meta.json").write_text(json.dumps(meta))
    metrics = train(
        cache, tmp_path / "m3", n_frames=2, hidden=16, layers=1, epochs=1, batch_size=4, workers=0
    )
    printed = capsys.readouterr().out
    assert "'train': 22" in printed  # 2 of the 4 train sequences, 11 frames each
    assert "2 train sequences seen by the encoder left out" in printed
    assert metrics["settings"]["encoder_train_half"] == 0
    assert 0.99 in [
        round(t, 2)
        for t in __import__(
            "emberwatch.temporal_detection.train_m3", fromlist=["THRESHOLDS"]
        ).THRESHOLDS
    ]
