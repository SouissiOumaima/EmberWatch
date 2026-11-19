"""Building and reading the embedding cache on tiny fake frames (needs torch and timm)."""

import json
import pickle

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")

from emberwatch.temporal_detection.data.embeddings import (  # noqa: E402
    EmbeddingCache,
    EmbeddingStackDataset,
)
from emberwatch.temporal_detection.embed_cache import build_cache  # noqa: E402
from emberwatch.temporal_detection.models.baseline import TileClassifier  # noqa: E402

SEQUENCES = {
    "20160604_FIRE_rm-n-mobo-c": "train",
    "20180504_FIRE_bh-n-mobo-c": "val",
    "20190610_FIRE_bh-w-mobo-c": "test",
}
OFFSETS = [-180, -120, -60, 60, 120]  # the frame at offset 0 is missing


def _tiny_loader(path):
    offset = int(path.stem.split("_")[1])
    rng = np.random.default_rng(abs(offset) + 7)
    base = 200 if offset >= 0 else 40
    return np.clip(base + rng.normal(0, 10, (64, 96, 3)), 0, 255).astype(np.uint8)


@pytest.fixture
def cache(tmp_path):
    root = tmp_path / "figlib"
    for sequence_id in SEQUENCES:
        folder = root / sequence_id
        folder.mkdir(parents=True)
        for offset in OFFSETS:
            (folder / f"{1_600_000_000 + offset}_{offset:+06d}.jpg").write_bytes(b"")
    splits = tmp_path / "splits.csv"
    pd.DataFrame(
        [(s, s.rsplit("_", 1)[0], s.rsplit("_", 1)[1], split) for s, split in SEQUENCES.items()],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)

    torch.manual_seed(0)
    model = TileClassifier("resnet18", pretrained=False)
    checkpoint = tmp_path / "best.pt"
    settings = {"backbone": "resnet18", "pooling": "max", "tile_size": 32, "overlap": 0}
    torch.save({"state_dict": model.state_dict(), "settings": settings, "epoch": 3}, checkpoint)
    out = tmp_path / "cache"
    meta = build_cache(
        [root], splits, checkpoint, out, batch_size=4, workers=0, loader=_tiny_loader
    )
    return out, meta, model


def test_cache_files_and_meta(cache):
    out, meta, model = cache
    assert {p.name for p in out.iterdir()} == {
        "frames.csv",
        "embeddings.npy",
        "tile_logits.npy",
        "meta.json",
    }
    assert (meta["frames"], meta["tiles"], meta["embedding_size"]) == (15, 6, 512)
    assert meta["checkpoint_epoch"] == 3 and set(meta["frame_auc_from_cache"]) == {
        "train",
        "val",
        "test",
    }
    assert json.loads((out / "meta.json").read_text())["dtype"] == "float16"
    embeddings = np.load(out / "embeddings.npy")
    assert embeddings.shape == (15, 6, 512) and embeddings.dtype == np.float16
    frames = pd.read_csv(out / "frames.csv")
    assert frames["row"].tolist() == list(range(15))
    assert frames["timestamp"].str.endswith("Z").all()


def test_cached_embeddings_match_the_encoder(cache):
    out, _, model = cache
    frames = pd.read_csv(out / "frames.csv")
    row = frames.index[
        (frames["sequence_id"] == "20180504_FIRE_bh-n-mobo-c") & (frames["offset_s"] == 60)
    ][0]
    image = _tiny_loader(type("P", (), {"stem": "x_+00060"})())
    tiles = np.stack([image[r : r + 32, c : c + 32] for r in (0, 32) for c in (0, 32, 64)])
    model.eval()
    with torch.no_grad():
        expected = model.embed(torch.from_numpy(tiles[None]))[0].numpy()
    cached = np.load(out / "embeddings.npy")[row].astype(np.float32)
    np.testing.assert_allclose(cached, expected, rtol=2e-2, atol=2e-2)
    logits = np.load(out / "tile_logits.npy")[row].astype(np.float32)
    with torch.no_grad():
        expected_logits = model.head(torch.from_numpy(expected)).squeeze(-1).numpy()
    np.testing.assert_allclose(logits, expected_logits, rtol=2e-2, atol=2e-2)


def test_stack_dataset_reads_the_cache(cache):
    out, _, _ = cache
    data = EmbeddingStackDataset(out, split="val", n_frames=3)
    assert len(data) == 5 and data.labels().tolist() == [0, 0, 0, 1, 1]
    first, gap = data[0], data[3]
    assert first["embeddings"].shape == (3, 6, 512) and first["embeddings"].dtype == np.float32
    assert first["dt_s"].tolist() == [0, 0]
    assert gap["dt_s"].tolist() == [60, 120]  # -120, -60, then +60 (offset 0 missing)
    assert (gap["label"], gap["offset_s"]) == (1, 60)
    whole = np.load(out / "embeddings.npy")
    np.testing.assert_array_equal(gap["embeddings"][-1], whole[gap["row"]].astype(np.float32))
    assert len(EmbeddingStackDataset(out, n_frames=2, pad="skip")) == 12


def test_dataset_pickles_without_the_arrays(cache):
    out, _, _ = cache
    data = EmbeddingStackDataset(EmbeddingCache(out), split="train", n_frames=2)
    data[0]  # opens the memory map
    copy = pickle.loads(pickle.dumps(data))
    assert copy.cache._embeddings is None
    np.testing.assert_array_equal(copy[4]["embeddings"], data[4]["embeddings"])
