"""Pixel-level evaluation of spread forecasts (AP, F1 on fire pixels).

Protocol of the NDWS paper (Huot et al., 2022): metrics per 1 km pixel on the fire class,
uncertain labels ignored, 1-pixel tile border excluded. The decision threshold of
probabilistic models is the one maximising F1 on the evaluation split, then applied to test.

Usage:
    python -m emberwatch.forecasting.evaluate --config configs/forecasting/default.yaml
    python -m emberwatch.forecasting.evaluate --checkpoint models/forecasting/unet_ndws.pt
"""

from __future__ import annotations

import argparse
import csv
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from emberwatch.common.io import load_yaml
from emberwatch.forecasting.baselines import (
    fit_logistic_regression,
    persistence_forecast,
    predict_logistic_regression,
    sample_training_pixels,
)
from emberwatch.forecasting.data.datacube import (
    NDWS_CHANNELS,
    UNCERTAIN,
    crop_border,
    load_ndws_arrays,
    load_or_compute_stats,
)

CSV_COLUMNS = [
    "model", "split", "ap", "precision", "recall", "f1", "threshold",
    "n_pixels", "fire_fraction", "border", "neighbourhood",
]  # fmt: skip


def _valid_pixels(prob: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    prob = np.asarray(prob, dtype=np.float64).ravel()
    target = np.asarray(target).ravel()
    if prob.shape != target.shape:
        raise ValueError(f"{prob.size} predictions for {target.size} labels")
    valid = target != UNCERTAIN
    return prob[valid], (target[valid] > 0)


def _precision_recall_curve(
    scores: np.ndarray, labels: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Precision, recall and threshold at each distinct score, highest score first."""
    order = np.argsort(-scores, kind="mergesort")
    scores, labels = scores[order], labels[order]
    last_of_group = np.r_[np.flatnonzero(np.diff(scores)), scores.size - 1]
    true_pos = np.cumsum(labels)[last_of_group]
    predicted_pos = last_of_group + 1
    return true_pos / predicted_pos, true_pos / true_pos[-1], scores[last_of_group]


def average_precision(scores: np.ndarray, labels: np.ndarray) -> float:
    """Area under the precision-recall curve, step-wise (same as scikit-learn).

    AP = sum_n (R_n - R_{n-1}) P_n over the distinct score thresholds.
    """
    scores = np.asarray(scores, dtype=np.float64).ravel()
    labels = np.asarray(labels, dtype=bool).ravel()
    if not labels.any():
        return float("nan")
    precision, recall, _ = _precision_recall_curve(scores, labels)
    return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))


def best_f1_threshold(prob: np.ndarray, target: np.ndarray) -> tuple[float, float]:
    """Threshold maximising F1 on valid pixels (predict fire if prob >= threshold), and F1."""
    scores, labels = _valid_pixels(prob, target)
    if not labels.any():
        return 0.5, float("nan")
    precision, recall, thresholds = _precision_recall_curve(scores, labels)
    with np.errstate(invalid="ignore", divide="ignore"):
        f1 = np.nan_to_num(2 * precision * recall / (precision + recall))
    best = int(np.argmax(f1))
    return float(thresholds[best]), float(f1[best])


def spread_metrics(
    prob: np.ndarray, target: np.ndarray, threshold: float = 0.5
) -> dict[str, float]:
    """Average precision, precision, recall and F1 on valid pixels (target >= 0)."""
    scores, labels = _valid_pixels(prob, target)
    predicted = scores >= threshold
    true_pos = float(np.sum(predicted & labels))
    precision = true_pos / predicted.sum() if predicted.any() else 0.0
    recall = true_pos / labels.sum() if labels.any() else float("nan")
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
    return {
        "ap": average_precision(scores, labels),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "threshold": float(threshold),
        "n_pixels": int(labels.size),
        "fire_fraction": float(labels.mean()) if labels.size else float("nan"),
    }


class ScoreHistogram:
    """Pixel counts per logit bin, for metrics over more pixels than the memory can sort.

    A full-image test year holds about 250 million pixels. Bins are narrow enough (0.0002 in
    logit) for the same AP as sorting all the scores, up to 4 decimals, and two histograms
    filled the same way share their thresholds.
    """

    def __init__(self, n_bins: int = 2**18, limit: float = 30.0) -> None:
        self.n_bins = n_bins
        self.limit = limit
        self.positive = np.zeros(n_bins, dtype=np.int64)
        self.negative = np.zeros(n_bins, dtype=np.int64)

    def bin_of(self, logit: float | np.ndarray) -> np.ndarray:
        scale = (self.n_bins - 1) / (2 * self.limit)
        clipped = np.clip(np.asarray(logit, dtype=np.float64), -self.limit, self.limit)
        return np.rint((clipped + self.limit) * scale).astype(np.int64)

    def update(
        self, logits: np.ndarray, target: np.ndarray, valid: np.ndarray | None = None
    ) -> None:
        """Add pixels; `target` is > 0 on fire and pixels where `valid` is False are ignored."""
        logits, target = np.asarray(logits), np.asarray(target)
        if logits.shape != target.shape:
            raise ValueError(f"{logits.shape} predictions for {target.shape} labels")
        keep = np.ones(target.shape, dtype=bool) if valid is None else np.asarray(valid)
        bins, fire = self.bin_of(logits[keep]), target[keep] > 0
        self.positive += np.bincount(bins[fire], minlength=self.n_bins)
        self.negative += np.bincount(bins[~fire], minlength=self.n_bins)

    def _curve(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Precision, recall and lowest included bin, highest scores first."""
        used = np.flatnonzero(self.positive + self.negative)[::-1]
        true_pos = np.cumsum(self.positive[used])
        predicted = np.cumsum(self.positive[used] + self.negative[used])
        return true_pos / predicted, true_pos / max(self.positive.sum(), 1), used

    def average_precision(self) -> float:
        if not self.positive.any():
            return float("nan")
        precision, recall, _ = self._curve()
        return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))

    def best_threshold(self) -> tuple[int, float]:
        """Bin maximising F1 (predict fire from this bin up), and that F1."""
        if not self.positive.any():
            return self.n_bins // 2, float("nan")
        precision, recall, used = self._curve()
        with np.errstate(invalid="ignore", divide="ignore"):
            f1 = np.nan_to_num(2 * precision * recall / (precision + recall))
        best = int(np.argmax(f1))
        return int(used[best]), float(f1[best])

    def probability(self, threshold: int) -> float:
        logit = threshold * 2 * self.limit / (self.n_bins - 1) - self.limit
        return float(1 / (1 + np.exp(-logit)))

    def metrics(self, threshold: int) -> dict[str, float]:
        """Same keys as `spread_metrics`, predicting fire from bin `threshold` up."""
        true_pos = float(self.positive[threshold:].sum())
        predicted = true_pos + float(self.negative[threshold:].sum())
        total_fire = float(self.positive.sum())
        n_pixels = int(total_fire + self.negative.sum())
        precision = true_pos / predicted if predicted else 0.0
        recall = true_pos / total_fire if total_fire else float("nan")
        f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
        return {
            "ap": self.average_precision(),
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "threshold": self.probability(threshold),
            "n_pixels": n_pixels,
            "fire_fraction": total_fire / n_pixels if n_pixels else float("nan"),
        }


def _persistence(prev_masks: np.ndarray) -> np.ndarray:
    return np.stack([persistence_forecast(m) for m in prev_masks])


def score_model(
    name: str,
    probs: dict[str, np.ndarray],
    targets: dict[str, np.ndarray],
    border: int,
    choose_threshold: bool = True,
    neighbourhood: int | None = None,
) -> list[dict]:
    """Metrics of one model on each split, with the protocol shared by every model.

    The threshold maximising F1 on the `eval` split is applied to all splits, unless
    `choose_threshold` is False (binary predictions, threshold 0.5).
    """
    threshold = 0.5
    if choose_threshold:
        eval_prob = crop_border(probs["eval"], border)
        threshold, _ = best_f1_threshold(eval_prob, crop_border(targets["eval"], border))
    rows = []
    for split, prob in probs.items():
        metrics = spread_metrics(
            crop_border(prob, border), crop_border(targets[split], border), threshold
        )
        rows.append(
            {
                "model": name,
                "split": split,
                **metrics,
                "border": border,
                "neighbourhood": neighbourhood,
            }  # fmt: skip
        )
    return rows


def evaluate_baselines(config: dict[str, Any], log: Callable[[str], None] = print) -> list[dict]:
    """Persistence and logistic regression on the NDWS evaluation and test splits."""
    cfg = config["data"]["ndws"]
    eval_cfg = config.get("evaluation", {})
    lr_cfg = config.get("baselines", {}).get("logistic_regression", {})
    channels = list(cfg.get("channels", NDWS_CHANNELS))
    border = int(eval_cfg.get("border", 1))
    size = int(lr_cfg.get("neighbourhood", 3))
    if border < size // 2:
        raise ValueError(f"border ({border}) must cover the neighbourhood radius ({size // 2})")
    prev_channel = channels.index("PrevFireMask")

    def arrays(split: str) -> tuple[np.ndarray, np.ndarray]:
        return load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], split, channels)

    train_inputs, train_target = arrays("train")
    stats = load_or_compute_stats(train_inputs, cfg)
    splits = {split: arrays(split) for split in ("eval", "test")}

    t0 = time.perf_counter()
    x, y = sample_training_pixels(
        train_inputs,
        train_target,
        stats,
        size=size,
        max_pixels=int(lr_cfg.get("max_train_pixels", 1_000_000)),
        seed=int(lr_cfg.get("seed", 0)),
    )
    log(f"logistic regression: {len(y)} pixels, {y.mean():.2%} fire, {x.shape[1]} features")
    model = fit_logistic_regression(x, y, max_iter=int(lr_cfg.get("max_iter", 1000)))
    log(f"logistic regression fitted in {time.perf_counter() - t0:.0f} s")

    targets = {split: target for split, (_, target) in splits.items()}
    persistence = {s: _persistence(inp[:, prev_channel]) for s, (inp, _) in splits.items()}
    logistic = {
        s: predict_logistic_regression(model, inp, stats, size) for s, (inp, _) in splits.items()
    }
    return [
        *score_model("persistence", persistence, targets, border, choose_threshold=False,
                     neighbourhood=1),
        *score_model("logistic_regression", logistic, targets, border, neighbourhood=size),
    ]  # fmt: skip


def evaluate_checkpoint(
    config: dict[str, Any],
    checkpoint: str | Path,
    max_samples: int | None = None,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """U-Net checkpoint on the full 64 x 64 tiles of the eval and test splits.

    Data paths come from `config` (the model may have been trained elsewhere); the
    normalisation statistics are the ones stored in the checkpoint.
    """
    from torch.utils.data import Subset

    from emberwatch.forecasting.data.datacube import ChannelStats
    from emberwatch.forecasting.data.ndws import load_ndws
    from emberwatch.forecasting.inference import (
        load_unet_checkpoint,
        predict_tiles,
        resolve_device,
    )

    device = resolve_device(config.get("train", {}).get("device", "auto"))
    model, info = load_unet_checkpoint(checkpoint, device)
    log(f"{checkpoint}: epoch {info.get('epoch')}, eval AP {info.get('eval_ap', float('nan')):.4f}")
    border = int(config.get("evaluation", {}).get("border", 1))
    stats = ChannelStats(**info["stats"])
    probs, targets = {}, {}
    for split, dataset in load_ndws(config, splits=("eval", "test"), stats=stats).items():
        if max_samples is not None:
            dataset = Subset(dataset, range(min(max_samples, len(dataset))))
        probs[split], targets[split] = predict_tiles(model, dataset, device)
    name = info["config"]["model"].get("name", "unet")
    return score_model(name, probs, targets, border)


def write_rows(rows: list[dict], path: str | Path, columns: list[str] = CSV_COLUMNS) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})


def format_table(rows: list[dict]) -> str:
    header = f"{'model':<20} {'split':<5} {'AP':>6} {'prec':>6} {'recall':>6} {'F1':>6} {'thr':>6}"
    lines = [header]
    for r in rows:
        lines.append(
            f"{r['model']:<20} {r['split']:<5} {100 * r['ap']:>6.1f} {100 * r['precision']:>6.1f} "
            f"{100 * r['recall']:>6.1f} {100 * r['f1']:>6.1f} {r['threshold']:>6.3f}"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default="configs/forecasting/default.yaml")
    parser.add_argument("--out", type=Path, default=None, help="CSV path (default from config).")
    parser.add_argument(
        "--checkpoint",
        type=Path,
        action="append",
        default=[],
        help="Also evaluate this model checkpoint (repeatable).",
    )
    args = parser.parse_args()
    config = load_yaml(args.config)
    out = args.out or Path(config["evaluation"]["reports_dir"]) / "ndws_baselines.csv"
    rows = evaluate_baselines(config)
    for checkpoint in args.checkpoint:
        rows += evaluate_checkpoint(config, checkpoint)
    write_rows(rows, out)
    print(format_table(rows))
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
