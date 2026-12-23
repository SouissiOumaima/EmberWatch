"""End-to-end check of the baseline training on tiny fake frames (needs torch and timm)."""

import json

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")

from emberwatch.temporal_detection.models.baseline import TileClassifier  # noqa: E402
from emberwatch.temporal_detection.train_baseline import train  # noqa: E402

SEQUENCES = {
    "20160604_FIRE_rm-n-mobo-c": "train",
    "20170520_FIRE_lp-s-mobo-c": "train",
    "20180504_FIRE_bh-n-mobo-c": "val",
    "20190610_FIRE_bh-w-mobo-c": "test",
}


def _tiny_loader(path):
    """Bright frames once smoke is visible, dark before: easy to learn."""
    offset = int(path.stem.split("_")[1])
    rng = np.random.default_rng(abs(offset))
    base = 200 if offset >= 0 else 40
    return np.clip(base + rng.normal(0, 10, (64, 96, 3)), 0, 255).astype(np.uint8)


def test_tile_classifier_shapes():
    model = TileClassifier("resnet18", pretrained=False)
    tiles = torch.randint(0, 255, (2, 6, 32, 32, 3), dtype=torch.uint8)
    tile_logits, frame_logits = model(tiles)
    assert tile_logits.shape == (2, 6) and frame_logits.shape == (2,)
    assert torch.equal(frame_logits, tile_logits.max(dim=1).values)
    assert model.embed(tiles).shape == (2, 6, model.embedding_size)
    smooth = TileClassifier("resnet18", pretrained=False, pooling="logsumexp")
    assert smooth(tiles)[1].shape == (2,)


def test_train_writes_predictions_and_metrics(tmp_path):
    root = tmp_path / "figlib"
    for sequence_id in SEQUENCES:
        folder = root / sequence_id
        folder.mkdir(parents=True)
        for offset in range(-240, 241, 60):
            (folder / f"{1_600_000_000 + offset}_{offset:+06d}.jpg").write_bytes(b"")
    splits = tmp_path / "splits.csv"
    pd.DataFrame(
        [(s, s.rsplit("_", 1)[0], s.rsplit("_", 1)[1], split) for s, split in SEQUENCES.items()],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)

    out = tmp_path / "run"
    metrics = train(
        [root],
        splits,
        out,
        backbone="resnet18",
        pretrained=False,
        epochs=2,
        frames_per_epoch=12,
        batch_size=2,
        workers=0,
        tile_size=32,
        overlap=0,
        loader=_tiny_loader,
    )
    for name in ("best.pt", "history.csv", "predictions_val.csv", "predictions_test.csv"):
        assert (out / name).exists()
    test = pd.read_csv(out / "predictions_test.csv")
    assert list(test.columns) == [
        "schema_version",
        "model_version",
        "sequence_id",
        "fire_id",
        "camera_id",
        "timestamp",
        "offset_s",
        "label",
        "score",
    ]
    assert len(test) == 9 and test["score"].between(0, 1).all()
    assert test["timestamp"].str.endswith("Z").all()
    saved = json.loads((out / "metrics.json").read_text())
    assert set(saved["test"]) == {"frame", "sequence"} and "auc" in saved["val"]["frame"]
    assert metrics["test"]["sequence"]["sequences"] == 1
    assert len(pd.read_csv(out / "history.csv")) == 2


def test_train_halves_keep_fires_together():
    from emberwatch.temporal_detection.train_baseline import train_halves

    ids = [
        "20190924_FIRE_wc-e-mobo-c",
        "20190925_FIRE_wc-e-mobo-c",  # next day: same fire
        "20200101_FIRE_rm-n-mobo-c",
        "20200301_FIRE_hp-s-mobo-c",
        "20200501_FIRE_bh-w-mobo-c",
        "20200701_FIRE_lp-n-mobo-c",
    ]
    halves = train_halves(ids, seed=0)
    assert set(halves) == set(ids) and set(halves.values()) == {0, 1}
    assert halves[ids[0]] == halves[ids[1]]
    assert sorted(list(halves.values()).count(h) for h in (0, 1)) == [3, 3]
    assert train_halves(ids, seed=0) == halves  # reproducible


def test_train_on_one_half(tmp_path):
    root, splits = tmp_path / "figlib", tmp_path / "splits.csv"
    sequences = {
        **SEQUENCES,
        "20200101_FIRE_rm-e-mobo-c": "train",
        "20200301_FIRE_hp-s-mobo-c": "train",
    }
    for sequence_id in sequences:
        folder = root / sequence_id
        folder.mkdir(parents=True)
        for offset in (-60, 60):
            (folder / f"{1_600_000_000 + offset}_{offset:+06d}.jpg").write_bytes(b"")
    pd.DataFrame(
        [(s, s.rsplit("_", 1)[0], s.rsplit("_", 1)[1], split) for s, split in sequences.items()],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)
    out = tmp_path / "run"
    train(
        [root],
        splits,
        out,
        backbone="resnet18",
        pretrained=False,
        epochs=1,
        frames_per_epoch=2,
        batch_size=1,
        workers=0,
        tile_size=32,
        overlap=0,
        loader=_tiny_loader,
        train_half=0,
    )
    settings = torch.load(out / "best.pt", map_location="cpu")["settings"]
    assert settings["train_half"] == 0 and len(settings["train_sequences"]) == 2
    assert set(settings["train_sequences"]) < {s for s, v in sequences.items() if v == "train"}
