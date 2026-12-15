"""Train and evaluate the single-frame baseline (work package 1.3).

Reads the FIgLib frames (local copy or the two Kaggle datasets), trains `TileClassifier` on
the train split with frame labels, keeps the epoch with the best validation AUC, and writes
to `--out`:

    best.pt                  weights and settings of the best epoch
    history.csv              loss and validation metrics per epoch
    predictions_val.csv      per-frame scores, I4 format
    predictions_test.csv     per-frame scores, I4 format
    metrics.json             frame and sequence metrics on val and test

Example (Kaggle, GPU):
    python -m emberwatch.temporal_detection.train_baseline \\
        --roots /kaggle/input/figlib-1040x1856-part1 /kaggle/input/figlib-1040x1856-part2 \\
        --out /kaggle/working/baseline
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.data.figlib import fire_groups, load_frame
from emberwatch.temporal_detection.data.sequences import FrameStackDataset, frame_table
from emberwatch.temporal_detection.evaluate import frame_metrics, sequence_metrics

SCHEMA_VERSION = "1.0"


def _collate(items: list[dict]) -> dict:
    import torch

    return {
        "tiles": torch.from_numpy(np.stack([item["tiles"][-1] for item in items])),  # B x N x ...
        "label": torch.tensor([item["label"] for item in items], dtype=torch.float32),
    }


def _labels(dataset: FrameStackDataset) -> np.ndarray:
    """Label of the current frame of every item of `dataset`, in order."""
    return dataset.frames["label"].to_numpy()[[picks[-1] for picks in dataset.stacks]]


def predict(model, dataset: FrameStackDataset, batch_size: int, workers: int, device) -> np.ndarray:
    """Smoke probability of every item of `dataset`, in order."""
    import torch
    from torch.utils.data import DataLoader

    loader = DataLoader(
        dataset, batch_size=batch_size, num_workers=workers, collate_fn=_collate, shuffle=False
    )
    model.eval()
    scores = []
    with torch.no_grad(), torch.autocast(device.type, enabled=device.type == "cuda"):
        for batch in loader:
            _, logits = model(batch["tiles"].to(device, non_blocking=True))
            scores.append(torch.sigmoid(logits.float()).cpu().numpy())
    return np.concatenate(scores) if scores else np.zeros(0)


def predictions_table(dataset: FrameStackDataset, scores: np.ndarray, version: str) -> pd.DataFrame:
    """Per-frame scores in the I4 format (`contracts/m3_predictions.example.csv`)."""
    current = dataset.frames.iloc[[picks[-1] for picks in dataset.stacks]]
    table = current[["sequence_id", "fire_id", "camera_id", "timestamp", "offset_s", "label"]]
    table = table.assign(
        timestamp=current["timestamp"].map(lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")),
        score=np.round(scores, 4),
    )
    table.insert(0, "model_version", version)
    table.insert(0, "schema_version", SCHEMA_VERSION)
    return table.reset_index(drop=True)


def train_halves(sequence_ids: list[str], seed: int = 0) -> dict[str, int]:
    """Split train sequences into halves 0 and 1, keeping each fire group in one half.

    Used to train the tile encoder on one half and M3 on the other, so that M3 learns on
    embeddings of frames the encoder never saw, like the val and test ones.
    """
    groups: dict[int, list[str]] = {}
    for sequence_id, group in fire_groups(sorted(set(sequence_ids))).items():
        groups.setdefault(group, []).append(sequence_id)
    order = sorted(groups)
    np.random.default_rng(seed).shuffle(order)
    half_of, sizes = {}, [0, 0]
    for group in sorted(order, key=lambda g: -len(groups[g])):  # largest groups first
        half = int(sizes[1] < sizes[0])
        sizes[half] += len(groups[group])
        half_of.update(dict.fromkeys(groups[group], half))
    return half_of


def train(
    roots: list[Path],
    splits: Path,
    out: Path,
    backbone: str = "resnet34",
    pretrained: bool = True,
    pooling: str = "max",
    epochs: int = 5,
    frames_per_epoch: int = 8000,
    batch_size: int = 4,
    lr: float = 1e-4,
    weight_decay: float = 1e-4,
    workers: int = 4,
    seed: int = 0,
    tile_size: int = 224,
    overlap: int = 20,
    max_sequences: int | None = None,
    train_half: int | None = None,
    loader: Callable[[Path], np.ndarray] = load_frame,
) -> dict:
    """Train, keep the best epoch on validation AUC, write predictions and metrics.

    With `train_half` (0 or 1), only that half of the train sequences is used
    (`train_halves`); the list is saved with the weights.
    """
    import torch
    from torch.utils.data import DataLoader, RandomSampler

    from emberwatch.temporal_detection.models.baseline import TileClassifier

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    out.mkdir(parents=True, exist_ok=True)

    frames = frame_table(roots, splits=splits)
    if max_sequences:  # quick trial: the first sequences of each split
        keep = (
            frames.groupby("split")["sequence_id"].unique().map(lambda s: list(s[:max_sequences]))
        )
        frames = frames[frames["sequence_id"].isin({s for ids in keep for s in ids})]
    train_ids = sorted(frames.loc[frames["split"] == "train", "sequence_id"].unique())
    if train_half is not None:
        half_of = train_halves(train_ids, seed=seed)
        train_ids = [s for s in train_ids if half_of[s] == train_half]
        frames = frames[(frames["split"] != "train") | frames["sequence_id"].isin(train_ids)]
    data = {
        split: FrameStackDataset(
            frames[frames["split"] == split],
            n_frames=1,
            tile_size=tile_size,
            overlap=overlap,
            loader=loader,
        )
        for split in ("train", "val", "test")
    }
    print({split: len(d) for split, d in data.items()}, "frames;", "device:", device, flush=True)

    model = TileClassifier(backbone, pretrained=pretrained, pooling=pooling).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scaler = torch.amp.GradScaler(enabled=device.type == "cuda")
    criterion = torch.nn.BCEWithLogitsLoss()
    sampler = RandomSampler(data["train"], num_samples=min(frames_per_epoch, len(data["train"])))
    train_loader = DataLoader(
        data["train"],
        batch_size=batch_size,
        sampler=sampler,
        num_workers=workers,
        collate_fn=_collate,
        drop_last=True,
    )
    settings = {
        "backbone": backbone,
        "pooling": pooling,
        "tile_size": tile_size,
        "overlap": overlap,
        "seed": seed,
        "train_half": train_half,
        "train_sequences": train_ids,
    }

    history, best_auc = [], -1.0
    for epoch in range(1, epochs + 1):
        model.train()
        start, losses = time.monotonic(), []
        for batch in train_loader:
            tiles = batch["tiles"].to(device, non_blocking=True)
            if random.random() < 0.5:  # horizontal flip; tile order does not matter for max
                tiles = tiles.flip(dims=(3,))
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device.type, enabled=device.type == "cuda"):
                _, logits = model(tiles)
                loss = criterion(logits.float(), batch["label"].to(device))
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            losses.append(loss.item())
        val_scores = predict(model, data["val"], batch_size * 2, workers, device)
        val = frame_metrics(_labels(data["val"]), val_scores)
        history.append(
            {
                "epoch": epoch,
                "train_loss": float(np.mean(losses)),
                **{f"val_{k}": v for k, v in val.items()},
                "minutes": (time.monotonic() - start) / 60,
            }
        )
        print(history[-1], flush=True)
        auc = -0.5 if np.isnan(val["auc"]) else val["auc"]  # NaN: one class only (trial)
        if auc >= best_auc:  # on a tie, keep the later epoch
            best_auc = auc
            torch.save(
                {"state_dict": model.state_dict(), "settings": settings, "epoch": epoch},
                out / "best.pt",
            )
    pd.DataFrame(history).to_csv(out / "history.csv", index=False)

    model.load_state_dict(torch.load(out / "best.pt", map_location=device)["state_dict"])
    version = f"baseline-{backbone}@0.1"
    metrics: dict = {
        "settings": settings,
        "best_epoch": int(torch.load(out / "best.pt", map_location="cpu")["epoch"]),
    }
    for split in ("val", "test"):
        scores = predict(model, data[split], batch_size * 2, workers, device)
        table = predictions_table(data[split], scores, version)
        table.to_csv(out / f"predictions_{split}.csv", index=False)
        metrics[split] = {
            "frame": frame_metrics(table["label"], table["score"]),
            "sequence": sequence_metrics(table) if len(table) else {},
        }
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float))
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--roots", nargs="+", type=Path, required=True)
    parser.add_argument("--splits", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--out", type=Path, default=Path("runs/baseline"))
    parser.add_argument("--backbone", default="resnet34")
    parser.add_argument("--pooling", choices=("max", "logsumexp"), default="max")
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--frames-per-epoch", type=int, default=8000)
    parser.add_argument("--batch-size", type=int, default=4, help="Frames (of 45 tiles) per batch.")
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-sequences", type=int, help="Quick trial: sequences per split.")
    parser.add_argument(
        "--train-half", type=int, choices=(0, 1), help="Train on one half of the train fires."
    )
    args = parser.parse_args(argv)

    metrics = train(
        args.roots,
        args.splits,
        args.out,
        backbone=args.backbone,
        pooling=args.pooling,
        epochs=args.epochs,
        frames_per_epoch=args.frames_per_epoch,
        batch_size=args.batch_size,
        lr=args.lr,
        workers=args.workers,
        seed=args.seed,
        max_sequences=args.max_sequences,
        train_half=args.train_half,
    )
    for split in ("val", "test"):
        print(split, json.dumps(metrics[split], indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
