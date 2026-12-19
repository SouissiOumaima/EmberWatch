"""Train and evaluate M3 on the cached tile embeddings, and compare it with the baseline.

Trains `SpatioTemporalHead` on the train split of an embedding cache (`embed_cache`), keeps
the epoch with the best validation AUC, and writes to `--out`:

    best.pt                  weights and settings of the best epoch
    history.csv              loss and validation metrics per epoch
    predictions_val.csv      per-frame scores, I4 format
    predictions_test.csv     per-frame scores, I4 format
    metrics.json             M3 and single-frame baseline, frame and sequence metrics, at the
                             0.5 threshold and at the threshold tuned on val

The baseline scores come from the tile logits of the same cache (top tile), so both models
are compared on exactly the same frames, with the same rule and the same threshold search.

Note: when the encoder was trained on all train fires, their cached embeddings are easier
than the val and test ones and M3 overfits them. Train the encoder on one half of the train
fires (`train_baseline --train-half 0`): the cache records it, and M3 then trains only on
the other half, whose embeddings the encoder never saw.

Example (Kaggle, GPU):
    python -m emberwatch.temporal_detection.train_m3 \\
        --cache /kaggle/input/.../embeddings --out /kaggle/working/m3 --n-frames 3
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.data.embeddings import EmbeddingCache, EmbeddingStackDataset
from emberwatch.temporal_detection.evaluate import frame_metrics, sequence_metrics

SCHEMA_VERSION = "1.0"
THRESHOLDS = np.round(np.r_[np.arange(0.05, 0.96, 0.05), 0.97, 0.98, 0.99], 2)


def _collate(items: list[dict]) -> dict:
    import torch

    return {
        "embeddings": torch.from_numpy(np.stack([item["embeddings"] for item in items])),
        "dt_s": torch.from_numpy(np.stack([item["dt_s"] for item in items])),
        "label": torch.tensor([item["label"] for item in items], dtype=torch.float32),
    }


def predict(model, dataset: EmbeddingStackDataset, batch_size: int, workers: int, device):
    """Smoke probability of every item of `dataset`, in order."""
    import torch
    from torch.utils.data import DataLoader

    loader = DataLoader(dataset, batch_size=batch_size, num_workers=workers, collate_fn=_collate)
    model.eval()
    scores = []
    with torch.no_grad():
        for batch in loader:
            _, logits = model(batch["embeddings"].to(device), batch["dt_s"].to(device))
            scores.append(torch.sigmoid(logits).cpu().numpy())
    return np.concatenate(scores) if scores else np.zeros(0)


def predictions_table(dataset: EmbeddingStackDataset, scores: np.ndarray, version: str):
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


def evaluate_scores(tables: dict[str, pd.DataFrame], k: int = 2, n: int = 3) -> dict:
    """Metrics at 0.5 and at the threshold that maximises the val sequence F1."""
    f1 = {t: sequence_metrics(tables["val"], k, n, float(t))["f1"] for t in THRESHOLDS}
    best = max(THRESHOLDS, key=lambda t: (round(f1[t], 6), t))  # tie: fewer false alarms
    result: dict = {"tuned_threshold": float(best)}
    for split, table in tables.items():
        result[split] = {
            name: {
                "frame": frame_metrics(table["label"], table["score"], threshold),
                "sequence": sequence_metrics(table, k, n, threshold),
            }
            for name, threshold in (("at_0.5", 0.5), ("tuned", float(best)))
        }
    return result


def train(
    cache_dir: Path,
    out: Path,
    n_frames: int = 3,
    temporal: str = "lstm",
    spatial: str = "transformer",
    hidden: int = 256,
    layers: int = 2,
    epochs: int = 15,
    batch_size: int = 64,
    lr: float = 3e-4,
    weight_decay: float = 1e-2,
    input_dropout: float = 0.2,
    noise: float = 0.1,
    aux_weight: float = 0.5,
    workers: int = 2,
    seed: int = 0,
    differences: bool = False,
) -> dict:
    import torch
    import torch.nn.functional as F
    from torch.utils.data import DataLoader

    from emberwatch.temporal_detection.models.st_model import build_st_model, model_version

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    out.mkdir(parents=True, exist_ok=True)

    cache = EmbeddingCache(cache_dir)
    # an encoder trained on one half of the train fires: M3 learns on the other half only
    seen = (
        set(cache.meta.get("train_sequences") or [])
        if cache.meta.get("train_half") is not None
        else set()
    )
    data = {
        s: EmbeddingStackDataset(
            cache, s, n_frames=n_frames, exclude=seen if s == "train" else None
        )
        for s in ("train", "val", "test")
    }
    print({s: len(d) for s, d in data.items()}, "frames; device:", device, flush=True)
    if seen:
        print(f"{len(seen)} train sequences seen by the encoder left out", flush=True)
    settings = {
        "n_frames": n_frames,
        "temporal": temporal,
        "spatial": spatial,
        "hidden": hidden,
        "layers": layers,
        "embedding_size": int(cache.meta["embedding_size"]),
        "n_tiles": int(cache.meta["tiles"]),
        "encoder": cache.meta["backbone"],
        "input_dropout": input_dropout,
        "noise": noise,
        "seed": seed,
        "encoder_train_half": cache.meta.get("train_half"),
        "differences": differences,
    }
    model = build_st_model(
        embedding_size=settings["embedding_size"],
        n_tiles=settings["n_tiles"],
        hidden=hidden,
        temporal=temporal,
        spatial=spatial,
        layers=layers,
        differences=differences,
    ).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    loader = DataLoader(
        data["train"],
        batch_size=batch_size,
        shuffle=True,
        num_workers=workers,
        collate_fn=_collate,
        drop_last=True,
    )
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        optimizer, max_lr=lr, total_steps=epochs * len(loader)
    )

    history, best_auc = [], -1.0
    for epoch in range(1, epochs + 1):
        model.train()
        start, losses = time.monotonic(), []
        for batch in loader:
            x = batch["embeddings"].to(device)
            x = F.dropout(x, input_dropout, training=True) + noise * torch.randn_like(x)
            labels = batch["label"].to(device)
            tile_logits, frame_logits = model(x, batch["dt_s"].to(device))
            loss = F.binary_cross_entropy_with_logits(frame_logits, labels)
            if aux_weight:  # the top tile must also see the smoke (multiple-instance)
                top = tile_logits.max(dim=1).values
                loss = loss + aux_weight * F.binary_cross_entropy_with_logits(top, labels)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            losses.append(loss.item())
        val = frame_metrics(data["val"].labels(), predict(model, data["val"], 256, workers, device))
        history.append(
            {
                "epoch": epoch,
                "train_loss": float(np.mean(losses)),
                **{f"val_{k}": v for k, v in val.items()},
                "minutes": (time.monotonic() - start) / 60,
            }
        )
        print(history[-1], flush=True)
        auc = -0.5 if np.isnan(val["auc"]) else val["auc"]
        if auc >= best_auc:  # on a tie, keep the later epoch
            best_auc = auc
            torch.save(
                {"state_dict": model.state_dict(), "settings": settings, "epoch": epoch},
                out / "best.pt",
            )
    pd.DataFrame(history).to_csv(out / "history.csv", index=False)

    saved = torch.load(out / "best.pt", map_location=device)
    model.load_state_dict(saved["state_dict"])
    version = model_version(settings)
    m3, baseline = {}, {}
    for split in ("val", "test"):
        scores = predict(model, data[split], 256, workers, device)
        m3[split] = predictions_table(data[split], scores, version)
        m3[split].to_csv(out / f"predictions_{split}.csv", index=False)
        rows = data[split]._rows[[picks[-1] for picks in data[split].stacks]]
        top = np.asarray(cache.tile_logits[rows], np.float32).max(axis=1)
        baseline[split] = predictions_table(data[split], 1 / (1 + np.exp(-top)), "baseline")
    metrics = {
        "settings": settings,
        "best_epoch": int(saved["epoch"]),
        "m3": evaluate_scores(m3),
        "baseline": evaluate_scores(baseline),
    }
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float))
    return metrics


def summary(metrics: dict) -> pd.DataFrame:
    """One row per model, split and threshold: the main numbers."""
    rows = []
    for name in ("baseline", "m3"):
        for split in ("val", "test"):
            for mode, values in metrics[name][split].items():
                frame, seq = values["frame"], values["sequence"]
                rows.append(
                    {
                        "model": name,
                        "split": split,
                        "threshold": mode,
                        "frame_auc": frame["auc"],
                        "frame_f1": frame["f1"],
                        "detected": seq["recall"],
                        "seq_f1": seq["f1"],
                        "ttd_mean_min": seq["mean_time_to_detection_min"],
                        "false_alarms_per_day": seq["false_alarms_per_camera_day"],
                    }
                )
    return pd.DataFrame(rows).round(3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--cache", type=Path, required=True, help="Embedding cache folder.")
    parser.add_argument("--out", type=Path, default=Path("runs/m3"))
    parser.add_argument("--n-frames", type=int, default=3)
    parser.add_argument("--temporal", choices=("lstm", "gru", "none"), default="lstm")
    parser.add_argument("--spatial", choices=("transformer", "none"), default="transformer")
    parser.add_argument("--hidden", type=int, default=256)
    parser.add_argument("--layers", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--input-dropout", type=float, default=0.2)
    parser.add_argument("--noise", type=float, default=0.1)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--differences", action="store_true", help="Add the embedding differences between frames."
    )
    args = parser.parse_args(argv)

    metrics = train(
        args.cache,
        args.out,
        n_frames=args.n_frames,
        temporal=args.temporal,
        spatial=args.spatial,
        hidden=args.hidden,
        layers=args.layers,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        input_dropout=args.input_dropout,
        noise=args.noise,
        workers=args.workers,
        seed=args.seed,
        differences=args.differences,
    )
    print(
        f"best epoch {metrics['best_epoch']}, tuned thresholds: baseline "
        f"{metrics['baseline']['tuned_threshold']}, m3 {metrics['m3']['tuned_threshold']}"
    )
    print(summary(metrics).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
