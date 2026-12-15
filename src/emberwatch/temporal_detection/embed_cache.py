"""Cache the tile embeddings of every FIgLib frame with the fine-tuned baseline encoder.

M3 adds a temporal and a spatial model on top of a tile encoder. Running the CNN on 45
tiles of every frame of every stack at each epoch would cost hours; computing each frame
once and training M3 on the cached embeddings takes minutes. The encoder is the one of the
single-frame baseline (`train_baseline`), already tuned to smoke.

Writes `frames.csv`, `embeddings.npy` (float16), `tile_logits.npy` and `meta.json` to `--out`
(see `emberwatch.temporal_detection.data.embeddings`). As a check, the frame scores read
back from the cache (top tile) are evaluated per split and stored in `meta.json`: they must
match the metrics of the baseline run.

Example (Kaggle, GPU):
    python -m emberwatch.temporal_detection.embed_cache \\
        --roots /kaggle/input/.../figlib_1040x1856_part1 /kaggle/input/.../figlib_1040x1856_part2 \\
        --checkpoint /kaggle/input/.../baseline/best.pt --out /kaggle/working/embeddings
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from emberwatch.temporal_detection.data.figlib import load_frame
from emberwatch.temporal_detection.data.sequences import FrameStackDataset, frame_table
from emberwatch.temporal_detection.evaluate import frame_metrics

FRAME_CSV_COLUMNS = [
    "row",
    "sequence_id",
    "fire_id",
    "camera_id",
    "split",
    "frame_index",
    "timestamp",
    "offset_s",
    "label",
]


def _collate(items: list[dict]):
    import torch

    return torch.from_numpy(np.stack([item["tiles"][-1] for item in items]))


def build_cache(
    roots: list[Path],
    splits: Path | None,
    checkpoint: Path,
    out: Path,
    batch_size: int = 8,
    workers: int = 4,
    max_sequences: int | None = None,
    loader: Callable[[Path], np.ndarray] = load_frame,
) -> dict:
    """Embed every frame of the split with the checkpoint's encoder; return `meta.json`."""
    import torch
    from torch.utils.data import DataLoader

    from emberwatch.temporal_detection.models.baseline import TileClassifier

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    saved = torch.load(checkpoint, map_location="cpu")
    settings = saved["settings"]
    model = TileClassifier(settings["backbone"], pretrained=False, pooling=settings["pooling"])
    model.load_state_dict(saved["state_dict"])
    model.to(device).eval()

    frames = frame_table(roots, splits=splits)
    if max_sequences:  # quick trial
        keep = sorted(frames["sequence_id"].unique())[:max_sequences]
        frames = frames[frames["sequence_id"].isin(keep)]
    dataset = FrameStackDataset(
        frames,
        n_frames=1,
        tile_size=settings["tile_size"],
        overlap=settings["overlap"],
        loader=loader,
    )
    n = len(dataset)
    n_tiles = dataset[0]["tiles"].shape[1]
    out.mkdir(parents=True, exist_ok=True)
    embeddings = np.lib.format.open_memmap(
        out / "embeddings.npy",
        mode="w+",
        dtype=np.float16,
        shape=(n, n_tiles, model.embedding_size),
    )
    tile_logits = np.zeros((n, n_tiles), dtype=np.float32)
    print(
        f"{n} frames, {n_tiles} tiles, embeddings {embeddings.shape}; device {device}", flush=True
    )

    batches = DataLoader(
        dataset, batch_size=batch_size, num_workers=workers, collate_fn=_collate, shuffle=False
    )
    start, done = time.monotonic(), 0
    with torch.no_grad(), torch.autocast(device.type, enabled=device.type == "cuda"):
        for tiles in batches:
            embedded = model.embed(tiles.to(device, non_blocking=True))
            logits = model.head(embedded).squeeze(-1)
            size = len(tiles)
            embeddings[done : done + size] = embedded.float().cpu().numpy().astype(np.float16)
            tile_logits[done : done + size] = logits.float().cpu().numpy()
            done += size
            if done % (batch_size * 250) < batch_size or done == n:
                minutes = (time.monotonic() - start) / 60
                print(f"{done}/{n} frames ({minutes:.1f} min)", flush=True)
    embeddings.flush()
    np.save(out / "tile_logits.npy", tile_logits.astype(np.float16))

    table = dataset.frames.drop(columns=["path"]).copy()  # same order as the dataset items
    table.insert(0, "row", np.arange(n))
    table["timestamp"] = table["timestamp"].map(lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ"))
    table[FRAME_CSV_COLUMNS].to_csv(out / "frames.csv", index=False)

    scores = 1 / (1 + np.exp(-tile_logits.max(axis=1)))  # baseline frame score: top tile
    check = {
        split: frame_metrics(
            table.loc[table["split"] == split, "label"],
            scores[(table["split"] == split).to_numpy()],
        )["auc"]
        for split in sorted(set(table["split"]) - {""})
    }
    meta = {
        **settings,
        "checkpoint": str(checkpoint),
        "checkpoint_epoch": int(saved.get("epoch", -1)),
        "frames": n,
        "tiles": int(n_tiles),
        "embedding_size": int(model.embedding_size),
        "dtype": "float16",
        "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "minutes": round((time.monotonic() - start) / 60, 1),
        "frame_auc_from_cache": check,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--roots", nargs="+", type=Path, required=True)
    parser.add_argument("--splits", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--checkpoint", type=Path, required=True, help="best.pt of the baseline.")
    parser.add_argument("--out", type=Path, default=Path("runs/embeddings"))
    parser.add_argument("--batch-size", type=int, default=8, help="Frames (of 45 tiles) per batch.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-sequences", type=int, help="Quick trial: first sequences only.")
    args = parser.parse_args(argv)

    meta = build_cache(
        args.roots,
        args.splits,
        args.checkpoint,
        args.out,
        batch_size=args.batch_size,
        workers=args.workers,
        max_sequences=args.max_sequences,
    )
    print(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
