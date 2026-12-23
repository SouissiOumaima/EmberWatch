"""Temperature scaling of the fold 1 models (U-Net last day, ConvLSTM T = 5).

The temperature is fitted on the 2020 validation full images only. ECE (15 bins), Brier score,
AP, F1 and the F1 threshold are then reported on the 2021 test full images, before and after;
the F1 threshold is chosen again on the calibrated validation images. The temperature is saved
in the checkpoint (`temperature`, `calibration`) and read by `export_forecast.py`.

Logit histograms of both splits are cached (`--cache`), so the table and the figure can be
rebuilt without running the models again (`--recompute` to refresh).

Usage:
    python scripts/forecasting/calibrate_wildfirespreadts.py
    python scripts/forecasting/calibrate_wildfirespreadts.py --no-save   # do not touch checkpoints
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wsts_fold1_report import (  # noqa: E402
    CHECKPOINTS,
    COLOURS,
    GRID,
    INK,
    INK_SECONDARY,
    LABELS,
    CommaFormatter,
    PairedWindows,
    fr,
    load_model,
    style,
)

from emberwatch.forecasting.calibration import (  # noqa: E402
    apply_affine,
    brier_counts,
    fit_affine_counts,
    fit_temperature_counts,
    histogram_logits,
    reliability_counts,
    rescale_histogram,
)
from emberwatch.forecasting.data.datacube import load_wildfirespreadts  # noqa: E402
from emberwatch.forecasting.evaluate import ScoreHistogram  # noqa: E402
from emberwatch.forecasting.inference import resolve_device  # noqa: E402
from emberwatch.forecasting.train_wildfirespreadts import model_predict  # noqa: E402

REPORTS = Path("reports/forecasting")
FIGURES = REPORTS / "figures"
MODELS = ("convlstm", "unet")
N_BINS = 15
MIN_PIXELS_SHOWN = 100  # reliability bins with fewer pixels are too noisy to plot
COLUMNS = [
    "model", "calibration", "temperature", "bias", "ece_15_bins", "brier", "brier_base_rate",
    "test_ap", "test_precision", "test_recall", "test_f1", "threshold", "val_f1", "val_ap",
    "test_pixels", "test_fire_fraction",
]  # fmt: skip


def split_dataset(config: dict, stats, years_key: str):
    cfg = config["data"]["wildfirespreadts"]
    return load_wildfirespreadts(
        cfg["test_root"],
        cfg[years_key],
        int(cfg["input_days"]),
        stats=stats,
        feature_set=cfg["feature_set"],
        drop_channels=cfg.get("drop_channels", [17]),
        first_target_day=int(cfg.get("first_target_day", 6)),
        pad_multiple=int(cfg.get("pad_multiple", 8)),
    )


def score_splits(device: torch.device, workers: int = 4) -> dict[str, dict[str, ScoreHistogram]]:
    """Raw-logit histograms of both models on the validation (2020) and test (2021) images."""
    loaded = {m: load_model(CHECKPOINTS[m], device) for m in MODELS}
    predict = {m: model_predict(loaded[m][0], m, device) for m in MODELS}
    out: dict[str, dict[str, ScoreHistogram]] = {m: {} for m in MODELS}
    for split, years_key in (("val", "val_years"), ("test", "test_years")):
        datasets = {m: split_dataset(loaded[m][1], loaded[m][2], years_key) for m in MODELS}
        pair = PairedWindows(datasets["unet"], datasets["convlstm"])
        for m in MODELS:
            out[m][split] = ScoreHistogram()
        for n, (_, x1, target, valid, x5) in enumerate(DataLoader(pair, 1, num_workers=workers)):
            for m, x in (("unet", x1), ("convlstm", x5)):
                out[m][split].update(predict[m](x), target.numpy(), valid.numpy())
            if (n + 1) % 500 == 0:
                print(f"  {split}: {n + 1} / {len(pair)} windows", flush=True)
    return out


def load_or_score(cache: Path, recompute: bool, device: torch.device):
    path = cache / "logit_histograms.npz"
    if path.is_file() and not recompute:
        data = np.load(path)
        out = {m: {} for m in MODELS}
        for m in MODELS:
            for split in ("val", "test"):
                hist = ScoreHistogram()
                hist.positive, hist.negative = data[f"{m}_{split}_pos"], data[f"{m}_{split}_neg"]
                out[m][split] = hist
        return out
    scored = score_splits(device)
    cache.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        **{
            f"{m}_{split}_{kind}": getattr(h, name)
            for m, splits in scored.items()
            for split, h in splits.items()
            for kind, name in (("pos", "positive"), ("neg", "negative"))
        },
    )
    return scored


def evaluate(val: ScoreHistogram, test: ScoreHistogram, temperature: float, bias: float) -> dict:
    """Test metrics with logits / `temperature` + `bias` (1 and 0 = no calibration)."""
    if temperature != 1.0 or bias != 0.0:
        val = rescale_histogram(val, temperature, bias)
        test = rescale_histogram(test, temperature, bias)
    threshold = val.best_threshold()[0]  # F1 threshold chosen on the (calibrated) validation
    scores = test.metrics(threshold)
    return {
        "scores": scores,
        "val_f1": val.metrics(threshold)["f1"],
        "val_ap": val.average_precision(),
    }


def probability_metrics(test: ScoreHistogram, temperature: float, bias: float) -> dict:
    z, pos, neg = histogram_logits(test)
    prob = apply_affine(z, temperature, bias)
    bins = reliability_counts(prob, pos, neg, N_BINS)
    base = pos.sum() / (pos.sum() + neg.sum())
    return {
        "bins": bins,
        "ece": bins.ece,
        "brier": brier_counts(prob, pos, neg),
        "base_rate_brier": float(base * (1 - base)),
    }


def reliability_figure(results: dict, path: Path) -> None:
    """Observed fire frequency against predicted probability, log-log (rare event)."""
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.8), height_ratios=[3, 1.3])
    variants = (
        ("before", "#8a8a8a", "avant", "-", 1.6),
        ("after", "#b9b9b9", "température seule", "--", 1.6),
        ("affine", None, "température + biais", "-", 2.4),
    )
    for col, model in enumerate(MODELS):
        top, bottom = axes[0, col], axes[1, col]
        style(top)
        style(bottom)
        top.plot(
            [1e-4, 1],
            [1e-4, 1],
            color=INK,
            linewidth=1,
            linestyle=":",
            label="calibration parfaite",
        )
        for key, colour, label, linestyle, width in variants:
            r = results[model][key]
            bins = r["bins"]
            shown = (bins.count >= MIN_PIXELS_SHOWN) & (bins.frequency > 0)
            top.plot(bins.mean_probability[shown], bins.frequency[shown], marker="o", markersize=5,
                     color=colour or COLOURS[model], linewidth=width, linestyle=linestyle,
                     markeredgecolor="white", markeredgewidth=1,
                     label=f"{label} : ECE {fr(r['ece'], 4)}, "
                           f"Brier {fr(r['brier'], 4)}")  # fmt: skip
        centres = (results[model]["before"]["bins"].edges[:-1] + 1 / (2 * N_BINS))[:N_BINS]
        for key, colour, offset in (
            ("before", "#8a8a8a", -0.012),
            ("affine", COLOURS[model], 0.012),
        ):
            bottom.bar(
                centres + offset, results[model][key]["bins"].count, width=0.022, color=colour
            )
        slope, bias = results[model]["slope"], results[model]["bias"]
        top.set_title(f"{LABELS[model]} : T = {fr(slope, 2)}, biais = {fr(bias, 2)}", color=INK,
                      fontsize=10, loc="left")  # fmt: skip
        top.set_xscale("log")
        top.set_yscale("log")
        top.set_xlim(1e-4, 1)
        top.set_ylim(1e-4, 1)
        top.set_xlabel("probabilité prédite (moyenne du casier)", color=INK_SECONDARY, fontsize=9)
        top.set_ylabel("fréquence observée de feu", color=INK_SECONDARY, fontsize=9)
        top.legend(loc="upper left", fontsize=8, frameon=False)
        top.grid(color=GRID, linewidth=0.6, which="major")
        bottom.set_yscale("log")
        bottom.set_xlim(0, 1)
        bottom.xaxis.set_major_formatter(CommaFormatter())
        bottom.set_xlabel("probabilité prédite (gris : avant ; couleur : température + biais)",
                          color=INK_SECONDARY, fontsize=9)  # fmt: skip
        bottom.set_ylabel("pixels (échelle log)", color=INK_SECONDARY, fontsize=9)
        bottom.grid(axis="y", color=GRID, linewidth=0.6)
    fig.text(
        0.01, 0.003,
        "Test 2021, images entières, 15 casiers de largeur égale, axes logarithmiques ; "
        f"paramètres ajustés sur la validation 2020. Casiers de moins de {MIN_PIXELS_SHOWN} "
        "pixels non tracés.",
        fontsize=8, color=INK_SECONDARY,
    )  # fmt: skip
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"-> {path}")


def save_calibration(model: str, temperature: float, bias: float, info: dict, backup: Path) -> None:
    path = CHECKPOINTS[model]
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    backup.mkdir(parents=True, exist_ok=True)
    target = backup / path.name
    if not target.exists():
        shutil.copy2(path, target)
    checkpoint["temperature"] = float(temperature)
    checkpoint["bias"] = float(bias)
    checkpoint["calibration"] = info
    torch.save(checkpoint, path)
    print(f"T {temperature:.4f}, bias {bias:.4f} saved in {path} (original copied to {target})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=Path("data/interim/wildfirespreadts_calibration")
    )
    parser.add_argument("--recompute", action="store_true")
    parser.add_argument("--no-save", action="store_true", help="leave the checkpoints unchanged")
    parser.add_argument(
        "--backup",
        type=Path,
        default=Path("data/interim/wildfirespreadts_calibration/checkpoints_before"),
    )
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    hists = load_or_score(args.cache, args.recompute, resolve_device(args.device))
    rows, results = [], {}
    for model in MODELS:
        val, test = hists[model]["val"], hists[model]["test"]
        z, pos, neg = histogram_logits(val)
        temperature = fit_temperature_counts(z, pos, neg)
        results[model] = {"temperature": temperature}
        slope, bias = fit_affine_counts(z, pos, neg)
        results[model].update(slope=slope, bias=bias)
        variants = (
            ("before", "none", 1.0, 0.0),
            ("after", "temperature", temperature, 0.0),
            ("affine", "temperature+bias (info)", slope, bias),
        )
        for key, name, t, b in variants:
            ev = evaluate(val, test, t, b)
            pm = probability_metrics(test, t, b)
            results[model][key] = pm
            s = ev["scores"]
            rows.append(
                {
                    "model": model,
                    "calibration": name,
                    "temperature": f"{t:.4f}",
                    "bias": f"{b:.4f}",
                    "ece_15_bins": f"{pm['ece']:.5f}",
                    "brier": f"{pm['brier']:.5f}",
                    "brier_base_rate": f"{pm['base_rate_brier']:.5f}",
                    "test_ap": f"{s['ap']:.4f}",
                    "test_precision": f"{s['precision']:.4f}",
                    "test_recall": f"{s['recall']:.4f}",
                    "test_f1": f"{s['f1']:.4f}",
                    "threshold": f"{s['threshold']:.4f}",
                    "val_f1": f"{ev['val_f1']:.4f}",
                    "val_ap": f"{ev['val_ap']:.4f}",
                    "test_pixels": s["n_pixels"],
                    "test_fire_fraction": f"{s['fire_fraction']:.5f}",
                }
            )
        if not args.no_save:
            info = {
                "method": "temperature and bias: sigmoid(logit / temperature + bias)",
                "fitted_on": "val_full 2020",
                "n_bins_ece": N_BINS,
                "test_ece_before": results[model]["before"]["ece"],
                "test_ece_after": results[model]["affine"]["ece"],
                "test_brier_before": results[model]["before"]["brier"],
                "test_brier_after": results[model]["affine"]["brier"],
            }
            save_calibration(model, slope, bias, info, args.backup)
    path = REPORTS / "wildfirespreadts_fold1_calibration.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"-> {path}")
    for r in rows:
        print(
            f"{r['model']:<9}{r['calibration'][:12]:<13}T {r['temperature']:>7} b {r['bias']:>8} "
            f"ECE {r['ece_15_bins']:>8} "
            f"Brier {r['brier']:>8} (base {r['brier_base_rate']}) AP {r['test_ap']} "
            f"F1 {r['test_f1']} thr {r['threshold']} P {r['test_precision']} R {r['test_recall']}"
        )
    FIGURES.mkdir(parents=True, exist_ok=True)
    reliability_figure(results, FIGURES / "fold1_reliability.png")


if __name__ == "__main__":
    main()
