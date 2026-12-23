"""Training entry point for spread models (U-Net on NDWS).

Training uses random 32 x 32 crops and a weighted BCE that ignores uncertain labels. After
each epoch the model is scored on the full eval tiles (AP, 1-pixel border excluded); the best
epoch is kept and training stops when the eval AP has not improved for `patience` epochs.

Usage:
    python -m emberwatch.forecasting.train --config configs/forecasting/unet.yaml --quick
    python -m emberwatch.forecasting.train --config configs/forecasting/unet.yaml
    python -m emberwatch.forecasting.train --config configs/forecasting/unet.yaml \
        --set data.ndws.raw_dir=/kaggle/input/next-day-wildfire-spread --set train.num_workers=4

Configs with `data.dataset: wildfirespreadts` run `train_wildfirespreadts.py`.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import random
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import torch
import yaml
from torch.utils.data import DataLoader, Subset

from emberwatch.common.io import load_yaml
from emberwatch.forecasting.data.datacube import crop_border
from emberwatch.forecasting.data.ndws import load_ndws
from emberwatch.forecasting.evaluate import average_precision, evaluate_checkpoint, format_table
from emberwatch.forecasting.inference import predict_tiles, resolve_device, save_checkpoint
from emberwatch.forecasting.losses import masked_bce_with_logits
from emberwatch.forecasting.models.unet import build_unet
from emberwatch.forecasting.optimisation import GradientStepper

# CPU smoke test: a few hundred samples and two epochs.
QUICK_OVERRIDES = {
    "train": {"epochs": 2, "batch_size": 32, "max_train_samples": 256, "max_eval_samples": 128,
              "checkpoint_name": "unet_ndws_quick.pt"},
    "mlflow": {"run_name": "unet-quick"},
}  # fmt: skip


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_config(path: str | Path) -> dict[str, Any]:
    """Load a YAML config; `extends: other.yaml` merges it over that file (same folder)."""
    path = Path(path)
    config = load_yaml(path)
    parent = config.pop("extends", None)
    if parent is None:
        return config
    return deep_merge(load_config(path.parent / parent), config)


def apply_overrides(config: dict[str, Any], items: list[str]) -> dict[str, Any]:
    """Apply `section.key=value` overrides; values are parsed as YAML (numbers, null...)."""
    for item in items:
        key, sep, raw = item.partition("=")
        if not sep:
            raise ValueError(f"override must look like section.key=value, got {item!r}")
        *parents, last = key.split(".")
        node = config
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = yaml.safe_load(raw)
    return config


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def _flatten(config: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat = {}
    for key, value in config.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(_flatten(value, f"{name}."))
        else:
            flat[name] = value
    return flat


class _Tracker:
    """Thin MLflow wrapper; does nothing when `mlflow.enabled` is false."""

    def __init__(self, config: Mapping[str, Any]) -> None:
        cfg = config.get("mlflow", {})
        self.enabled = bool(cfg.get("enabled", True))
        self.cfg = cfg
        self.config = config

    @contextlib.contextmanager
    def run(self) -> Iterator[None]:
        if not self.enabled:
            yield
            return
        import mlflow

        self.mlflow = mlflow
        uri = self.cfg.get("tracking_uri", "sqlite:///mlruns/mlflow.db")
        if uri.startswith("sqlite:///"):
            # SQLite creates the database file but not its folder.
            Path(uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(self.cfg.get("experiment", "forecasting"))
        with mlflow.start_run(run_name=self.cfg.get("run_name")):
            mlflow.log_params({k: str(v)[:500] for k, v in _flatten(self.config).items()})
            yield

    def metrics(self, values: Mapping[str, float], step: int | None = None) -> None:
        if self.enabled:
            self.mlflow.log_metrics(dict(values), step=step)


def _limit(dataset, max_samples: int | None, seed: int):
    if max_samples is None or max_samples >= len(dataset):
        return dataset
    indices = np.random.default_rng(seed).choice(len(dataset), size=max_samples, replace=False)
    return Subset(dataset, sorted(indices.tolist()))


def eval_ap(model: torch.nn.Module, dataset, device: torch.device, border: int) -> float:
    prob, target = predict_tiles(model, dataset, device)
    prob, target = crop_border(prob, border), crop_border(target, border)
    valid = target != -1
    return average_precision(prob[valid], target[valid] > 0)


def train(config: dict[str, Any], log: Callable[[str], None] = print) -> Path:
    """Train the U-Net described by `config` and return the path of the best checkpoint."""
    cfg = config["train"]
    seed = int(cfg.get("seed", 0))
    set_seed(seed)
    device = resolve_device(cfg.get("device", "auto"))
    border = int(config.get("evaluation", {}).get("border", 1))

    datasets = load_ndws(config, splits=("train", "eval"))
    # Stored in the checkpoint so that evaluation uses exactly the training normalisation.
    stats_record = asdict(datasets["train"].stats)
    train_set = _limit(datasets["train"], cfg.get("max_train_samples"), seed)
    eval_set = _limit(datasets["eval"], cfg.get("max_eval_samples"), seed)
    loader = DataLoader(
        train_set,
        batch_size=int(cfg["batch_size"]),
        shuffle=True,
        drop_last=True,
        num_workers=int(cfg.get("num_workers", 0)),
        generator=torch.Generator().manual_seed(seed),
    )
    channels = config["data"]["ndws"]["channels"]
    model = build_unet(len(channels), **config["model"]["unet"]).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=float(cfg["lr"]), weight_decay=float(cfg.get("weight_decay", 0))
    )
    stepper = GradientStepper(
        model,
        optimizer,
        device,
        amp=bool(cfg.get("amp", False)),
        accumulation_steps=int(cfg.get("accumulation_steps", 1)),
        grad_clip=cfg.get("grad_clip"),
    )
    pos_weight = float(cfg.get("pos_weight", 1.0))
    patience = int(cfg.get("early_stopping_patience", 5))
    checkpoint = Path(cfg.get("checkpoint_dir", "models/forecasting")) / cfg.get(
        "checkpoint_name", "unet_ndws.pt"
    )
    log(
        f"device {device}, {len(train_set)} train / {len(eval_set)} eval samples, "
        f"{sum(p.numel() for p in model.parameters()) / 1e6:.2f} M parameters"
    )

    tracker = _Tracker(config)
    with tracker.run():
        best_ap, best_epoch, waited = -1.0, 0, 0
        for epoch in range(1, int(cfg["epochs"]) + 1):
            start = time.perf_counter()
            model.train()
            total, batches = 0.0, 0
            for x, y, valid in loader:
                x, y, valid = x.to(device), y.to(device), valid.to(device)
                with stepper.autocast():
                    loss = masked_bce_with_logits(model(x), y, valid, pos_weight)
                stepper.backward(loss)
                total += loss.item()
                batches += 1
            stepper.step()
            train_loss = total / max(batches, 1)
            ap = eval_ap(model, eval_set, device, border)
            tracker.metrics({"train_loss": train_loss, "eval_ap": ap}, step=epoch)
            improved = ap > best_ap
            if improved:
                best_ap, best_epoch, waited = ap, epoch, 0
                save_checkpoint(
                    checkpoint, model, config, epoch=epoch, eval_ap=ap, stats=stats_record
                )
            else:
                waited += 1
            log(
                f"epoch {epoch:3d}  loss {train_loss:.4f}  eval AP {ap:.4f}"
                f"{'  *' if improved else ''}  ({time.perf_counter() - start:.0f} s)"
            )
            if waited >= patience:
                log(f"early stopping: no improvement for {patience} epochs")
                break

        log(f"best epoch {best_epoch}, eval AP {best_ap:.4f}, saved to {checkpoint}")
        rows = evaluate_checkpoint(config, checkpoint, cfg.get("max_eval_samples"), log=log)
        log(format_table(rows))
        for row in rows:
            keys = ("ap", "precision", "recall", "f1", "threshold")
            tracker.metrics({f"{row['split']}_{k}": row[k] for k in keys})
    return checkpoint


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default="configs/forecasting/unet.yaml")
    parser.add_argument("--quick", action="store_true", help="CPU smoke test (2 short epochs).")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override a config value, e.g. --set train.epochs=10 (repeatable).",
    )
    args = parser.parse_args()
    config = load_config(args.config)
    if config["data"].get("dataset") == "wildfirespreadts":
        from emberwatch.forecasting.train_wildfirespreadts import run

        run(config, "train", args.quick, args.overrides)
        return
    if args.quick:
        config = deep_merge(config, QUICK_OVERRIDES)
    train(apply_overrides(config, args.overrides))


if __name__ == "__main__":
    main()
