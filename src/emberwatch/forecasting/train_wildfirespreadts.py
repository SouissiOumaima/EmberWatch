"""WildfireSpreadTS protocol: baselines, training and ablation on one fold of years.

Fold: train 2018-2019 on crops, early stopping on 2020 crops, F1 threshold on 2020 full images,
test on 2021 full images. The authors of the dataset call this split `data_fold_id=0`.
Validation and test targets start on day 6 of each fire, so T = 1, 3 and 5 are scored on the
same pixels; training uses every window. Main metric: AP over all fire pixels of the split.
Windows without fire on the target day are kept everywhere: removing them from test would hide
false alarms on fires that stop.

Usage:
    python -m emberwatch.forecasting.train_wildfirespreadts --mode train --quick
    python -m emberwatch.forecasting.train_wildfirespreadts --mode baselines
    python -m emberwatch.forecasting.train_wildfirespreadts --mode ablation
    python -m emberwatch.forecasting.train_wildfirespreadts --mode windows
    python -m emberwatch.forecasting.train_wildfirespreadts --mode all
"""

from __future__ import annotations

import argparse
import copy
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

from emberwatch.forecasting.baselines import (
    fit_logistic_regression,
    padded_neighbourhood_features,
    sample_window_pixels,
)
from emberwatch.forecasting.data.datacube import (
    WildfireSpreadTSDataset,
    WstsStats,
    load_or_compute_wsts_stats,
    load_wildfirespreadts,
    summarize_windows,
)
from emberwatch.forecasting.evaluate import ScoreHistogram, write_rows
from emberwatch.forecasting.inference import resolve_device, save_checkpoint
from emberwatch.forecasting.losses import masked_bce_with_logits
from emberwatch.forecasting.models.convlstm import build_convlstm
from emberwatch.forecasting.models.unet import build_unet
from emberwatch.forecasting.train import (
    _Tracker,
    apply_overrides,
    deep_merge,
    load_config,
    set_seed,
)

Predict = Callable[[torch.Tensor], np.ndarray]

COLUMNS = [
    "model", "input_days", "feature_set", "channels", "val_ap_crops", "val_ap", "val_f1",
    "test_ap", "test_precision", "test_recall", "test_f1", "threshold", "best_epoch",
    "test_pixels", "test_fire_fraction",
]  # fmt: skip
WINDOW_COLUMNS = ["split", "input_days", "fires", "windows", "empty_target", "empty_fraction"]

# Table 5 of the WildfireSpreadTS paper: mean test AP and std over 12 folds, by model and
# number of input days, for the vegetation and multi feature sets.
PAPER_TEST_AP = {
    ("persistence", 1, "vegetation"): (0.193, 0.065),
    ("persistence", 1, "multi"): (0.193, 0.065),
    ("logistic_regression", 1, "vegetation"): (0.279, 0.092),
    ("logistic_regression", 1, "multi"): (0.288, 0.091),
    ("unet", 1, "vegetation"): (0.328, 0.090),
    ("unet", 1, "multi"): (0.341, 0.085),
    ("convlstm", 5, "vegetation"): (0.306, 0.082),
    ("convlstm", 5, "multi"): (0.310, 0.085),
}
PAPER_UTAE = (0.372, 0.088)
# Table 2: persistence AP by test year. It has no parameter, so it should match ours
# exactly and it shows how hard each year is: 2021 is the easiest, 2019 the hardest.
PAPER_PERSISTENCE_AP = {2018: 0.187, 2019: 0.105, 2020: 0.194, 2021: 0.287}

# CPU smoke test: two fires per year, one short epoch.
QUICK_OVERRIDES = {
    "data": {"wildfirespreadts": {
        "max_fires": 2,
        "stats_file": "data/processed/wildfirespreadts/channel_stats_quick.json",
    }},
    "train": {"epochs": 1, "batch_size": 2, "num_workers": 0, "max_steps": 4, "device": "cpu",
              "checkpoint_name": "wildfirespreadts_quick.pt"},
    "baselines": {"logistic_regression": {"max_train_pixels": 20000, "max_iter": 100}},
    "ablation": {"input_days": [1, 5]},
    "mlflow": {"run_name": "wildfirespreadts-quick"},
}  # fmt: skip


def data_config(config: Mapping[str, Any]) -> Mapping[str, Any]:
    return config["data"]["wildfirespreadts"]


def load_stats(config: Mapping[str, Any]) -> WstsStats:
    cfg = data_config(config)
    return load_or_compute_wsts_stats(
        cfg["root"], cfg["train_years"], cfg.get("stats_file"), cfg.get("max_fires")
    )


def build_splits(config: Mapping[str, Any], stats: WstsStats) -> dict[str, WildfireSpreadTSDataset]:
    """The four datasets of the protocol, for the input days and features of `config`."""
    cfg = data_config(config)
    common = {
        "input_days": int(cfg["input_days"]),
        "stats": stats,
        "feature_set": cfg["feature_set"],
        "drop_channels": cfg.get("drop_channels", [17]),
        "pad_multiple": int(cfg.get("pad_multiple", 8)),
        "max_fires": cfg.get("max_fires"),
    }
    first = int(cfg.get("first_target_day", 6))
    patch = int(cfg["patch_size"])
    val_years, test_years = cfg["val_years"], cfg["test_years"]
    return {
        "train": load_wildfirespreadts(
            cfg["root"], cfg["train_years"], patch_size=patch, random_crop=True, **common
        ),
        "val_crops": load_wildfirespreadts(
            cfg["root"], val_years, patch_size=patch, first_target_day=first, **common
        ),
        "val_full": load_wildfirespreadts(
            cfg["test_root"], val_years, first_target_day=first, **common
        ),
        "test_full": load_wildfirespreadts(
            cfg["test_root"], test_years, first_target_day=first, **common
        ),
    }


def score_dataset(predict: Predict, dataset: WildfireSpreadTSDataset, workers: int = 0):
    """Histogram of the predictions; images differ in size, so one at a time."""
    histogram = ScoreHistogram()
    loader = DataLoader(dataset, batch_size=1, num_workers=workers)
    for x, target, valid in loader:
        histogram.update(predict(x), target.numpy(), valid.numpy())
    return histogram


def evaluate_protocol(
    name: str,
    predict: Predict,
    splits: Mapping[str, WildfireSpreadTSDataset],
    workers: int = 0,
    choose_threshold: bool = True,
    **extra: Any,
) -> dict[str, Any]:
    """Threshold on the full validation images, then AP and F1 on the full test images.

    Binary predictions (persistence) keep the threshold of probability 0.5.
    """
    val = score_dataset(predict, splits["val_full"], workers)
    test = score_dataset(predict, splits["test_full"], workers)
    threshold = val.best_threshold()[0] if choose_threshold else val.n_bins // 2
    scores = test.metrics(threshold)
    return {
        "model": name,
        "input_days": splits["test_full"].input_days,
        "channels": len(splits["test_full"].layout.names),
        "val_ap": val.average_precision(),
        "val_f1": val.metrics(threshold)["f1"],
        "test_ap": scores["ap"],
        "test_precision": scores["precision"],
        "test_recall": scores["recall"],
        "test_f1": scores["f1"],
        "threshold": scores["threshold"],
        "test_pixels": scores["n_pixels"],
        "test_fire_fraction": scores["fire_fraction"],
        **extra,
    }


def run_baselines(config: dict[str, Any], log: Callable[[str], None] = print) -> list[dict]:
    """Persistence and 3 x 3 logistic regression, on the last day before the target."""
    config = deep_merge(config, {"data": {"wildfirespreadts": {"input_days": 1}}})
    cfg = data_config(config)
    workers = int(config["train"].get("num_workers", 0))
    splits = build_splits(config, load_stats(config))
    fire_channel = splits["train"].layout.fire_channel
    extra = {"feature_set": cfg["feature_set"]}

    def persistence(x: torch.Tensor) -> np.ndarray:
        return np.where(x[:, -1, fire_channel].numpy() > 0, 30.0, -30.0)

    rows = [evaluate_protocol("persistence", persistence, splits, workers,
                              choose_threshold=False, **extra)]  # fmt: skip
    log(format_rows(rows))

    lr_cfg = config.get("baselines", {}).get("logistic_regression", {})
    size = int(lr_cfg.get("neighbourhood", 3))
    plain = load_wildfirespreadts(
        cfg["root"],
        cfg["train_years"],
        1,
        stats=splits["train"].stats,
        feature_set=cfg["feature_set"],
        drop_channels=cfg.get("drop_channels", [17]),
        max_fires=cfg.get("max_fires"),
    )
    start = time.perf_counter()
    loader = DataLoader(plain, batch_size=1, num_workers=workers)
    x, y = sample_window_pixels(
        loader,
        len(plain),
        size,
        int(lr_cfg.get("max_train_pixels", 1_000_000)),
        int(lr_cfg.get("seed", 0)),
    )
    log(f"logistic regression: {len(y)} pixels, {y.mean():.3%} fire, {x.shape[1]} features")
    model = fit_logistic_regression(x, y, max_iter=int(lr_cfg.get("max_iter", 1000)))
    log(f"logistic regression fitted in {time.perf_counter() - start:.0f} s")

    def logistic(x: torch.Tensor) -> np.ndarray:
        day = x[0, -1].numpy()
        features = padded_neighbourhood_features(day, size)
        scores = model.decision_function(features.reshape(-1, features.shape[-1]))
        return scores.reshape(1, *day.shape[-2:])

    rows.append(evaluate_protocol("logistic_regression", logistic, splits, workers, **extra))
    log(format_rows(rows))
    return rows


def build_model(config: Mapping[str, Any], in_channels: int) -> torch.nn.Module:
    model_cfg = config["model"]
    if model_cfg["architecture"] == "unet":
        return build_unet(in_channels, **model_cfg["unet"])
    if model_cfg["architecture"] == "convlstm":
        return build_convlstm(in_channels, **model_cfg["convlstm"])
    raise ValueError(f"unknown architecture {model_cfg['architecture']!r}")


def model_predict(model: torch.nn.Module, architecture: str, device: torch.device) -> Predict:
    """Logits of a batch of windows; the U-Net only sees the last day."""

    @torch.no_grad()
    def predict(x: torch.Tensor) -> np.ndarray:
        model.eval()
        x = x.to(device)
        logits = model(x[:, -1] if architecture == "unet" else x)
        return logits.float().cpu().numpy()

    return predict


def train_model(config: dict[str, Any], log: Callable[[str], None] = print) -> dict[str, Any]:
    """Train the model of `config`, then apply the protocol to its best epoch."""
    cfg = config["train"]
    data_cfg = data_config(config)
    seed = int(cfg.get("seed", 0))
    set_seed(seed)
    device = resolve_device(cfg.get("device", "auto"))
    architecture = config["model"]["architecture"]
    splits = build_splits(config, load_stats(config))
    in_channels = len(splits["train"].layout.names)
    if architecture == "unet" and int(data_cfg["input_days"]) != 1:
        raise ValueError("the U-Net takes one day: set data.wildfirespreadts.input_days=1")

    workers = int(cfg.get("num_workers", 0))
    loader = DataLoader(
        splits["train"],
        batch_size=int(cfg["batch_size"]),
        shuffle=True,
        drop_last=True,
        num_workers=workers,
        generator=torch.Generator().manual_seed(seed),
        persistent_workers=workers > 0,
    )
    model = build_model(config, in_channels).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=float(cfg["lr"]), weight_decay=float(cfg.get("weight_decay", 0.01))
    )
    use_amp = bool(cfg.get("amp", False)) and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    pos_weight = float(cfg.get("pos_weight", 1.0))
    patience = int(cfg.get("early_stopping_patience", 10))
    max_steps = cfg.get("max_steps")
    feature_set = data_cfg["feature_set"]
    days = int(data_cfg["input_days"])
    name = f"{architecture}_T{days}_{feature_set}"
    checkpoint = Path(cfg.get("checkpoint_dir", "models/forecasting")) / cfg.get(
        "checkpoint_name", f"wildfirespreadts_{name}.pt"
    )
    predict = model_predict(model, architecture, device)
    log(
        f"{name}: device {device}, {len(splits['train'])} train windows, "
        f"{in_channels} channels, {sum(p.numel() for p in model.parameters()) / 1e6:.2f} M "
        "parameters"
    )

    tracker = _Tracker(deep_merge(config, {"mlflow": {"run_name": name}}))
    with tracker.run():
        best_ap, best_epoch, waited = -1.0, 0, 0
        for epoch in range(1, int(cfg["epochs"]) + 1):
            start = time.perf_counter()
            model.train()
            total, batches = 0.0, 0
            for x, y, valid in loader:
                x, y, valid = x.to(device), y.to(device), valid.to(device)
                optimizer.zero_grad(set_to_none=True)
                with torch.autocast(device.type, enabled=use_amp):
                    logits = model(x[:, -1] if architecture == "unet" else x)
                    loss = masked_bce_with_logits(logits, y, valid, pos_weight)
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), float(cfg.get("grad_clip", 1.0)))
                scaler.step(optimizer)
                scaler.update()
                total += loss.item()
                batches += 1
                if max_steps is not None and batches >= int(max_steps):
                    break
            train_loss = total / max(batches, 1)
            ap = score_dataset(predict, splits["val_crops"], workers).average_precision()
            tracker.metrics({"train_loss": train_loss, "val_ap_crops": ap}, step=epoch)
            improved = best_epoch == 0 or ap > best_ap
            if improved:
                best_ap, best_epoch, waited = ap, epoch, 0
                save_checkpoint(
                    checkpoint,
                    model,
                    config,
                    epoch=epoch,
                    val_ap=ap,
                    stats=asdict(splits["train"].stats),
                )
            else:
                waited += 1
            log(
                f"epoch {epoch:3d}  loss {train_loss:.4f}  val AP crops {ap:.4f}"
                f"{'  *' if improved else ''}  ({time.perf_counter() - start:.0f} s)"
            )
            if waited >= patience:
                log(f"early stopping: no improvement for {patience} epochs")
                break

        state = torch.load(checkpoint, map_location=device, weights_only=True)["model_state"]
        model.load_state_dict(state)
        row = evaluate_protocol(
            architecture,
            predict,
            splits,
            workers,
            feature_set=feature_set,
            val_ap_crops=best_ap,
            best_epoch=best_epoch,
        )
        tracker.metrics({k: row[k] for k in ("val_ap", "test_ap", "test_f1", "threshold")})
    log(format_rows([row]))
    return row


def with_settings(
    config: Mapping[str, Any], input_days: int, feature_set: str, architecture: str
) -> dict[str, Any]:
    return deep_merge(
        config,
        {
            "data": {"wildfirespreadts": {"input_days": input_days, "feature_set": feature_set}},
            "model": {"architecture": architecture},
        },
    )


def run_ablation(config: dict[str, Any], log: Callable[[str], None] = print) -> list[dict]:
    """ConvLSTM for each T on the first feature set, then the best T on the second.

    The best T is chosen on the validation AP, never on the test year.
    """
    cfg = config["ablation"]
    first, second = cfg["first_feature_set"], cfg["second_feature_set"]
    rows = [
        train_model(with_settings(config, int(days), first, "convlstm"), log)
        for days in cfg["input_days"]
    ]
    best = max(rows, key=lambda r: r["val_ap"])
    log(f"best T on validation: {best['input_days']} (AP {best['val_ap']:.4f})")
    rows.append(train_model(with_settings(config, best["input_days"], second, "convlstm"), log))
    return rows


def report_windows(config: dict[str, Any], log: Callable[[str], None] = print) -> list[dict]:
    """Windows without fire on the target day, per split and number of input days."""
    stats = load_stats(config)
    rows = []
    for days in config["ablation"]["input_days"]:
        current = deep_merge(config, {"data": {"wildfirespreadts": {"input_days": int(days)}}})
        for split, dataset in build_splits(current, stats).items():
            counts = summarize_windows(dataset)
            rows.append(
                {
                    "split": split,
                    "input_days": int(days),
                    **counts,
                    "empty_fraction": counts["empty_target"] / max(counts["windows"], 1),
                }
            )
            log(str(rows[-1]))
    return rows


def format_rows(rows: list[dict]) -> str:
    header = (
        f"{'model':<20} {'T':>2} {'features':<11} {'val AP':>7} {'test AP':>8} {'prec':>6} "
        f"{'recall':>6} {'F1':>6} {'thr':>6}"
    )
    lines = [header]
    for r in rows:
        lines.append(
            f"{r['model']:<20} {r['input_days']:>2} {r['feature_set']:<11} "
            f"{r['val_ap']:>7.3f} {r['test_ap']:>8.3f} {r['test_precision']:>6.3f} "
            f"{r['test_recall']:>6.3f} {r['test_f1']:>6.3f} {r['threshold']:>6.3f}"
        )
    return "\n".join(lines)


def format_paper_comparison(rows: list[dict], test_year: int = 2021) -> str:
    """Our single fold next to the 12-fold means of the paper, on matching settings.

    AP is also given relative to the persistence of the same set of test years, because a
    single fold inherits the difficulty of its test year.
    """
    ours_base = next((r["test_ap"] for r in rows if r["model"] == "persistence"), None)
    paper_base = PAPER_TEST_AP[("persistence", 1, "vegetation")][0]
    lines = [
        f"{'model':<20} {'T':>2} {'features':<11} {'fold AP':>8} {'x persist.':>10} "
        f"{'paper AP (12 folds)':>21} {'x persist.':>10}"
    ]
    for r in rows:
        paper = PAPER_TEST_AP.get((r["model"], r["input_days"], r["feature_set"]))
        text = "no direct match" if paper is None else f"{paper[0]:.3f} +/- {paper[1]:.3f}"
        ratio = "" if paper is None else f"{paper[0] / paper_base:.2f}"
        ours = "" if ours_base is None else f"{r['test_ap'] / ours_base:.2f}"
        lines.append(
            f"{r['model']:<20} {r['input_days']:>2} {r['feature_set']:<11} "
            f"{r['test_ap']:>8.3f} {ours:>10} {text:>21} {ratio:>10}"
        )
    utae = f"{PAPER_UTAE[0]:.3f} +/- {PAPER_UTAE[1]:.3f}"
    lines.append(
        f"{'utae (not trained)':<20} {5:>2} {'vegetation':<11} {'':>8} {'':>10} {utae:>21} "
        f"{PAPER_UTAE[0] / paper_base:>10.2f}"
    )
    lines.append(
        f"persistence of the paper on {test_year}: AP {PAPER_PERSISTENCE_AP[test_year]:.3f} "
        f"(mean of the four years {paper_base:.3f}): {test_year} is one fold, not the mean"
    )
    return "\n".join(lines)


def run(
    config: dict[str, Any],
    mode: str = "train",
    quick: bool = False,
    overrides: list[str] | None = None,
    log: Callable[[str], None] = print,
) -> list[dict]:
    config = copy.deepcopy(config)
    if quick:
        config = deep_merge(config, QUICK_OVERRIDES)
    config = apply_overrides(config, overrides or [])
    reports = Path(config["evaluation"]["reports_dir"])
    suffix = "_quick" if quick else ""
    if mode == "windows":
        rows = report_windows(config, log)
        write_rows(rows, reports / f"wildfirespreadts_windows{suffix}.csv", WINDOW_COLUMNS)
        return rows

    rows: list[dict] = []
    if mode in ("baselines", "all"):
        rows += run_baselines(config, log)
    if mode == "all":
        feature_set = data_config(config)["feature_set"]
        rows.append(train_model(with_settings(config, 1, feature_set, "unet"), log))
    if mode in ("ablation", "all"):
        rows += run_ablation(config, log)
    if mode == "train":
        rows.append(train_model(config, log))
    out = reports / f"wildfirespreadts_fold1_{mode}{suffix}.csv"
    write_rows(rows, out, COLUMNS)
    log(format_rows(rows))
    log(format_paper_comparison(rows))
    log(f"saved to {out}")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default="configs/forecasting/convlstm.yaml")
    parser.add_argument(
        "--mode", choices=("train", "baselines", "ablation", "windows", "all"), default="train"
    )
    parser.add_argument("--quick", action="store_true", help="CPU smoke test on a few fires.")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override a config value, e.g. --set train.epochs=10 (repeatable).",
    )
    args = parser.parse_args()
    run(load_config(args.config), args.mode, args.quick, args.overrides)


if __name__ == "__main__":
    main()
