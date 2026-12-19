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


def test_differences_add_the_change_since_the_previous_frame():
    torch.manual_seed(0)
    model = build_st_model(embedding_size=DIM, n_tiles=TILES, hidden=16, layers=1,
                           differences=True)  # fmt: skip
    assert model.project[0].in_features == 2 * DIM
    seen = []
    model.project.register_forward_hook(lambda module, inputs, output: seen.append(inputs[0]))
    x = torch.randn(2, 3, TILES, DIM)
    tile_logits, frame_logits = model(x, torch.full((2, 2), 60.0))
    assert tile_logits.shape == (2, TILES) and frame_logits.shape == (2,)
    inputs = seen[0]
    assert torch.equal(inputs[..., :DIM], x)
    assert torch.equal(inputs[:, 0, :, DIM:], torch.zeros(2, TILES, DIM))  # oldest frame
    assert torch.allclose(inputs[:, 2, :, DIM:], x[:, 2] - x[:, 1])
    # a single frame: no difference, the model still runs
    assert model(x[:, :1])[1].shape == (2,)


def test_train_with_differences_records_it(cache, tmp_path):
    from emberwatch.temporal_detection.models.st_model import model_version

    metrics = train(cache, tmp_path / "m3d", n_frames=3, hidden=16, layers=1, epochs=2,
                    batch_size=8, workers=0, differences=True)  # fmt: skip
    assert metrics["settings"]["differences"] is True
    test = pd.read_csv(tmp_path / "m3d" / "predictions_test.csv")
    assert test["model_version"].iloc[0] == "m3-lstm-transformer-t3-diff@0.1"
    saved = torch.load(tmp_path / "m3d" / "best.pt", map_location="cpu")
    model = build_st_model(embedding_size=DIM, n_tiles=TILES, hidden=16, layers=1,
                           differences=saved["settings"]["differences"])  # fmt: skip
    model.load_state_dict(saved["state_dict"])  # the checkpoint reloads with its setting
    old = {"temporal": "lstm", "spatial": "transformer", "n_frames": 5}  # before the option
    assert model_version(old) == "m3-lstm-transformer-t5@0.1"


def test_ablation_runs_both_variants_and_summarizes(cache, tmp_path):
    from emberwatch.temporal_detection.ablate_differences import main

    out = tmp_path / "ablation"
    assert main(["--cache", str(cache), "--out", str(out), "--seeds", "0", "1", "--n-frames",
                 "2", "--epochs", "1", "--batch-size", "8", "--workers", "0"]) == 0  # fmt: skip
    runs = pd.read_csv(out / "ablation_runs.csv")
    assert len(runs) == 2 * 2 * 2 * 2  # variants x seeds x models x splits
    table = pd.read_csv(out / "ablation_summary.csv")
    assert set(table["variant"]) == {"without_differences", "with_differences",
                                     "baseline (top tile)"}  # fmt: skip
    assert (table.loc[table["variant"] != "baseline (top tile)", "seeds"] == 2).all()
    text = (out / "ablation_summary.md").read_text(encoding="utf-8")
    assert "| with_differences | test | 2 |" in text and " ± " in text
    assert (out / "with_differences_seed1" / "best.pt").exists()
