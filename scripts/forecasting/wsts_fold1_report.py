"""Results table and figures of the WildfireSpreadTS fold 1 run (train 2018-2019, test 2021).

Reads the CSV files of the run (not the *_quick.csv smoke tests), the training logs and the
two checkpoints, and writes:

- reports/forecasting/wildfirespreadts_fold1_results.csv   test 2021 full images, four models
- reports/forecasting/wildfirespreadts_fold1_bootstrap.csv  fire-level bootstrap of the AP
- reports/forecasting/figures/fold1_training_curves.png
- reports/forecasting/figures/fold1_test_ap_f1.png
- reports/forecasting/figures/fold1_examples.png

Steps `results`, `curves` and `bars` only read CSV files and logs. Steps `bootstrap` and
`examples` run both checkpoints on the 2021 test fires (GPU if available) and need
data/processed/wildfirespreadts_full.

Usage:
    python scripts/forecasting/wsts_fold1_report.py
    python scripts/forecasting/wsts_fold1_report.py --steps results curves bars
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date
from pathlib import Path

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from matplotlib.colors import ListedColormap, LogNorm
from matplotlib.ticker import ScalarFormatter
from torch.utils.data import DataLoader, Dataset

from emberwatch.forecasting.calibration import apply_affine
from emberwatch.forecasting.data.datacube import WstsStats, load_wildfirespreadts, wsts_layout
from emberwatch.forecasting.evaluate import ScoreHistogram, average_precision
from emberwatch.forecasting.inference import resolve_device
from emberwatch.forecasting.train_wildfirespreadts import (
    PAPER_TEST_AP,
    PAPER_UTAE,
    build_model,
    model_predict,
)

REPORTS = Path("reports/forecasting")
FIGURES = REPORTS / "figures"
MODELS_DIR = Path("models/forecasting")
RESULT_FILES = {
    "persistence": REPORTS / "wildfirespreadts_fold1_baselines.csv",
    "logistic_regression": REPORTS / "wildfirespreadts_fold1_baselines.csv",
    "unet": REPORTS / "wildfirespreadts_fold1_unet_T1_veg.csv",
    "convlstm": REPORTS / "wildfirespreadts_fold1_convlstm_T5_veg.csv",
}
LOGS = {
    "unet": REPORTS / "logs/20261215_1244_unet_T1_veg.log",
    "convlstm": REPORTS / "logs/20261215_1244_convlstm_T5_veg.log",
}
CHECKPOINTS = {
    "unet": MODELS_DIR / "wildfirespreadts_unet_T1_vegetation.pt",
    "convlstm": MODELS_DIR / "wildfirespreadts_convlstm_T5_vegetation.pt",
}
PAPER_KEY = {
    "persistence": ("persistence", 1, "vegetation"),
    "logistic_regression": ("logistic_regression", 1, "vegetation"),
    "unet": ("unet", 1, "vegetation"),
    "convlstm": ("convlstm", 5, "vegetation"),
}
LABELS = {
    "persistence": "Persistance",
    "logistic_regression": "Régression logistique",
    "unet": "U-Net (dernier jour)",
    "convlstm": "ConvLSTM (T = 5)",
}
# Entity colours, the same in every figure (validated categorical slots; persistence is grey).
COLOURS = {
    "persistence": "#8a8a8a",
    "logistic_regression": "#257de0",
    "unet": "#f47230",
    "convlstm": "#00b894",
}
INK, INK_SECONDARY, GRID = "#191919", "#666666", "#e3e3e3"
MIN_WINDOW_FIRE_PIXELS = 200  # windows used to pick the example fires
SAMPLE_FIRE, SAMPLE_DAY = "fire_25410483", date(2021, 8, 15)  # the I6 sample export
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_BINS = 2**14

RESULT_COLUMNS = [
    "model", "input_days", "feature_set", "channels", "val_ap_crops", "val_ap", "test_ap",
    "test_precision", "test_recall", "test_f1", "threshold", "best_epoch", "ap_over_persistence",
    "paper_ap_mean", "paper_ap_std", "paper_ratio_over_persistence", "test_pixels",
    "test_fire_fraction",
]  # fmt: skip


# ----------------------------------------------------------------------------------- results
def read_rows() -> dict[str, dict]:
    rows = {}
    for model, path in RESULT_FILES.items():
        with path.open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if row["model"] == model:
                    rows[model] = row
    missing = set(RESULT_FILES) - set(rows)
    if missing:
        raise SystemExit(f"no result row for {sorted(missing)}")
    return rows


def results_table() -> list[dict]:
    rows = read_rows()
    persistence = float(rows["persistence"]["test_ap"])
    paper_persistence = PAPER_TEST_AP[PAPER_KEY["persistence"]][0]
    out = []
    for model, row in rows.items():
        paper_mean, paper_std = PAPER_TEST_AP[PAPER_KEY[model]]
        out.append(
            {
                **{k: row[k] for k in ("model", "input_days", "feature_set", "channels")},
                "val_ap_crops": row["val_ap_crops"],
                "val_ap": row["val_ap"],
                "test_ap": row["test_ap"],
                "test_precision": row["test_precision"],
                "test_recall": row["test_recall"],
                "test_f1": row["test_f1"],
                "threshold": row["threshold"],
                "best_epoch": row["best_epoch"],
                "ap_over_persistence": f"{float(row['test_ap']) / persistence:.2f}",
                "paper_ap_mean": paper_mean,
                "paper_ap_std": paper_std,
                "paper_ratio_over_persistence": f"{paper_mean / paper_persistence:.2f}",
                "test_pixels": row["test_pixels"],
                "test_fire_fraction": row["test_fire_fraction"],
            }
        )
    path = REPORTS / "wildfirespreadts_fold1_results.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_COLUMNS)
        writer.writeheader()
        writer.writerows(out)
    print(f"-> {path}")
    header = f"{'model':<22}{'val AP':>8}{'test AP':>9}{'prec':>7}{'recall':>8}{'F1':>7}"
    print(header + f"{'thr':>8}{'epoch':>7}{'AP/pers':>9}{'paper':>7}")
    for r in out:
        print(
            f"{r['model']:<22}{float(r['val_ap']):>8.4f}{float(r['test_ap']):>9.4f}"
            f"{float(r['test_precision']):>7.3f}{float(r['test_recall']):>8.3f}"
            f"{float(r['test_f1']):>7.3f}{float(r['threshold']):>8.4f}"
            f"{r['best_epoch'] or '-':>7}{r['ap_over_persistence']:>9}"
            f"{r['paper_ratio_over_persistence']:>7}"
        )
    print(f"paper UTAE (not trained here): ratio {PAPER_UTAE[0] / paper_persistence:.2f}")
    return out


# ------------------------------------------------------------------------------------ curves
def parse_log(path: Path) -> dict[str, list]:
    pattern = re.compile(r"epoch\s+(\d+)\s+loss\s+([\d.]+)\s+val AP crops\s+([\d.]+)(\s+\*)?")
    epochs, loss, ap, best = [], [], [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        m = pattern.match(line.strip())
        if m:
            epochs.append(int(m.group(1)))
            loss.append(float(m.group(2)))
            ap.append(float(m.group(3)))
            if m.group(4):
                best = int(m.group(1))
    return {"epoch": epochs, "loss": loss, "ap": ap, "best": best}


def fr(value: float, digits: int = 2) -> str:
    """Number with a decimal comma, as in the written report."""
    return f"{value:.{digits}f}".replace(".", ",")


class CommaFormatter(ScalarFormatter):
    """Tick labels with a decimal comma."""

    def __init__(self) -> None:
        super().__init__(useOffset=False)

    def __call__(self, x, pos=None):
        return super().__call__(x, pos).replace(".", ",")


def style(ax) -> None:
    ax.set_facecolor("white")
    ax.yaxis.set_major_formatter(CommaFormatter())
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_SECONDARY, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def curves_figure() -> None:
    logs = {m: parse_log(p) for m, p in LOGS.items()}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for key, ylabel, title in (
        ("loss", "perte d'entraînement (BCE pondérée)", "Perte d'entraînement"),
        ("ap", "AP sur les recadrages 2020", "AP de validation (recadrages 128 × 128, 2020)"),
    ):
        ax = axes[0 if key == "loss" else 1]
        style(ax)
        for model, log in logs.items():
            colour = COLOURS[model]
            ax.plot(log["epoch"], log[key], color=colour, linewidth=2)
            end = log["epoch"][-1]
            ax.annotate(
                LABELS[model], (end, log[key][-1]), xytext=(4, 0), textcoords="offset points",
                color=INK, fontsize=8, va="center",
            )  # fmt: skip
            if key == "ap":
                b = log["best"]
                ax.plot(b, log["ap"][b - 1], marker="o", markersize=7, color=colour,
                        markeredgecolor="white", markeredgewidth=1.5)  # fmt: skip
                above = model == "convlstm"
                ax.annotate(
                    f"meilleure époque {b} : {fr(log['ap'][b - 1], 4)}", (b, log["ap"][b - 1]),
                    xytext=(b, 0.434 if above else 0.318), textcoords="data",
                    color=INK, fontsize=8, ha="center",
                    arrowprops={"arrowstyle": "-", "color": colour, "linewidth": 1},
                )  # fmt: skip
        ax.set_xlabel("époque", color=INK_SECONDARY, fontsize=9)
        ax.set_ylabel(ylabel, color=INK_SECONDARY, fontsize=9)
        ax.set_title(title, color=INK, fontsize=10, loc="left")
        ax.set_xlim(0, max(len(log["epoch"]) for log in logs.values()) + 9)
    axes[1].set_ylim(0.3, 0.45)
    fig.text(
        0.01, 0.005,
        "Arrêt anticipé après 10 époques sans amélioration ; le point marque l'époque conservée "
        "(point de contrôle utilisé pour le test).",
        fontsize=8, color=INK_SECONDARY,
    )  # fmt: skip
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path = FIGURES / "fold1_training_curves.png"
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"-> {path}")


# --------------------------------------------------------------------------------- bar chart
def bars_figure(rows: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, key, title in (
        (axes[0], "test_ap", "Précision moyenne (AP), test 2021"),
        (axes[1], "test_f1", "F1 sur les pixels de feu, test 2021"),
    ):
        style(ax)
        for i, row in enumerate(rows):
            value = float(row[key])
            ax.bar(i, value, width=0.62, color=COLOURS[row["model"]])
            ax.text(i, value + 0.012, fr(value, 4), ha="center", fontsize=9, color=INK)
        ax.set_xticks(range(len(rows)), [LABELS[r["model"]].replace(" (", "\n(") for r in rows])
        ax.tick_params(axis="x", labelsize=8, colors=INK)
        ax.set_ylim(0, 0.7)
        ax.set_title(title, color=INK, fontsize=10, loc="left")
    fig.text(
        0.01, 0.005,
        "WildfireSpreadTS, un seul pli (entraînement 2018-2019, test 2021, images entières), "
        "une graine : pas comparable aux moyennes sur 12 plis de l'article.",
        fontsize=8, color=INK_SECONDARY,
    )  # fmt: skip
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path = FIGURES / "fold1_test_ap_f1.png"
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"-> {path}")


# ----------------------------------------------------------------- predictions (bootstrap, maps)
class PairedWindows(Dataset):
    """Same test windows for the U-Net (one day) and the ConvLSTM (five days)."""

    def __init__(self, unet, convlstm) -> None:
        if unet.windows != convlstm.windows or unet.files != convlstm.files:
            raise ValueError("the two datasets do not hold the same windows")
        self.unet, self.convlstm = unet, convlstm

    def __len__(self) -> int:
        return len(self.unet)

    def __getitem__(self, i: int):
        return (i, *self.unet[i], self.convlstm[i][0])


def load_model(path: Path, device: torch.device):
    checkpoint = torch.load(path, map_location=device, weights_only=True)
    config = checkpoint["config"]
    stats = WstsStats(**checkpoint["stats"])
    data_cfg = config["data"]["wildfirespreadts"]
    layout = wsts_layout(data_cfg["feature_set"], data_cfg.get("drop_channels", [17]))
    model = build_model(config, len(layout.names)).to(device)
    model.load_state_dict(checkpoint["model_state"])
    return model, config, stats, layout


def test_dataset(config: dict, stats: WstsStats):
    cfg = config["data"]["wildfirespreadts"]
    return load_wildfirespreadts(
        cfg["test_root"],
        cfg["test_years"],
        int(cfg["input_days"]),
        stats=stats,
        feature_set=cfg["feature_set"],
        drop_channels=cfg.get("drop_channels", [17]),
        first_target_day=int(cfg.get("first_target_day", 6)),
        pad_multiple=int(cfg.get("pad_multiple", 8)),
    )


def fire_dates(path: str) -> list[date]:
    with h5py.File(path, "r") as f:
        return [
            date.fromisoformat(d.decode() if isinstance(d, bytes) else str(d))
            for d in f.attrs["dates"]
        ]


def run_test_fires(device: torch.device, workers: int = 4) -> dict:
    """Score the 2021 full images: global histograms, one histogram per fire, AP per window."""
    unet, unet_cfg, unet_stats, unet_layout = load_model(CHECKPOINTS["unet"], device)
    conv, conv_cfg, conv_stats, _ = load_model(CHECKPOINTS["convlstm"], device)
    predict_unet = model_predict(unet, "unet", device)
    predict_conv = model_predict(conv, "convlstm", device)
    pair = PairedWindows(test_dataset(unet_cfg, unet_stats), test_dataset(conv_cfg, conv_stats))
    fire_channel = unet_layout.fire_channel
    names = ("persistence", "unet", "convlstm")
    n_fires = len(pair.unet.files)
    full = {m: ScoreHistogram() for m in names}
    per_fire = {m: [ScoreHistogram(BOOTSTRAP_BINS) for _ in range(n_fires)] for m in names}
    windows = []
    loader = DataLoader(pair, batch_size=1, num_workers=workers)
    for n, (i, x1, target, valid, x5) in enumerate(loader):
        i = int(i)
        fire, t = pair.unet.windows[i]
        target_np, valid_np = target.numpy(), valid.numpy()
        logits = {
            "persistence": np.where(x1[:, -1, fire_channel].numpy() > 0, 30.0, -30.0),
            "unet": predict_unet(x1),
            "convlstm": predict_conv(x5),
        }
        row = {"fire": fire, "t": t, "n_fire": int(((target_np > 0) & valid_np).sum())}
        keep = valid_np[0]
        labels = target_np[0][keep] > 0
        for m in names:
            full[m].update(logits[m], target_np, valid_np)
            per_fire[m][fire].update(logits[m], target_np, valid_np)
            row[f"ap_{m}"] = average_precision(logits[m][0][keep], labels)
        windows.append(row)
        if (n + 1) % 500 == 0:
            print(f"  {n + 1} / {len(pair)} windows", flush=True)
    return {"pair": pair, "full": full, "per_fire": per_fire, "windows": windows,
            "models": {"unet": (unet, unet_layout), "convlstm": (conv, None)},
            "device": device}  # fmt: skip


def bootstrap(scored: dict) -> list[dict]:
    """Resample the test fires with replacement; AP of each model on the same resamples."""
    names = ("persistence", "unet", "convlstm")
    n_fires = len(scored["per_fire"]["unet"])
    pos = {m: np.stack([h.positive for h in scored["per_fire"][m]]) for m in names}
    neg = {m: np.stack([h.negative for h in scored["per_fire"][m]]) for m in names}
    rng = np.random.default_rng(0)
    probe = ScoreHistogram(BOOTSTRAP_BINS)

    def ap(m: str, w: np.ndarray) -> float:
        probe.positive, probe.negative = w @ pos[m], w @ neg[m]
        return probe.average_precision()

    full_weights = np.ones(n_fires, dtype=np.int64)
    point = {m: ap(m, full_weights) for m in names}
    exact = {m: scored["full"][m].average_precision() for m in names}
    draws = {m: [] for m in names}
    for _ in range(BOOTSTRAP_RESAMPLES):
        w = np.bincount(rng.integers(0, n_fires, n_fires), minlength=n_fires)
        for m in names:
            draws[m].append(ap(m, w))
    d = {m: np.array(v) for m, v in draws.items()}

    def interval(a: np.ndarray) -> tuple[float, float]:
        return float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))

    rows = []
    for label, values, estimate in (
        ("AP persistence", d["persistence"], point["persistence"]),
        ("AP U-Net", d["unet"], point["unet"]),
        ("AP ConvLSTM", d["convlstm"], point["convlstm"]),
        ("AP U-Net / persistence", d["unet"] / d["persistence"],
         point["unet"] / point["persistence"]),
        ("AP ConvLSTM / persistence", d["convlstm"] / d["persistence"],
         point["convlstm"] / point["persistence"]),
        ("AP ConvLSTM - AP U-Net", d["convlstm"] - d["unet"], point["convlstm"] - point["unet"]),
    ):  # fmt: skip
        low, high = interval(values)
        rows.append({"quantity": label, "estimate": f"{estimate:.4f}",
                     "ci95_low": f"{low:.4f}", "ci95_high": f"{high:.4f}"})  # fmt: skip
    share = float(np.mean(d["convlstm"] > d["unet"]))
    rows.append({"quantity": "share of resamples with ConvLSTM > U-Net",
                 "estimate": f"{share:.3f}", "ci95_low": "", "ci95_high": ""})  # fmt: skip
    print(f"fires {n_fires}, resamples {BOOTSTRAP_RESAMPLES}, {BOOTSTRAP_BINS} bins")
    print("  AP check, 2^18 bins vs 2^14 bins: "
          + ", ".join(f"{m} {exact[m]:.4f}/{point[m]:.4f}" for m in names))  # fmt: skip
    for r in rows:
        print(f"  {r['quantity']:<42} {r['estimate']:>8} [{r['ci95_low']}, {r['ci95_high']}]")
    path = REPORTS / "wildfirespreadts_fold1_bootstrap.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"-> {path}")
    return rows


# ------------------------------------------------------------------------------ example maps
def pick_examples(scored: dict) -> list[tuple[str, int, str]]:
    """Windows chosen by rule, not by looks: the I6 sample, then ConvLSTM AP quantiles."""
    pair = scored["pair"]
    windows = scored["windows"]
    chosen: list[tuple[str, int, str]] = []
    for i, (fire, t) in enumerate(pair.unet.windows):
        stem = Path(pair.unet.files[fire]).stem
        if stem == SAMPLE_FIRE and fire_dates(pair.unet.files[fire])[t] == SAMPLE_DAY:
            chosen.append(("exemple de l'export I6", i, stem))
    candidates = [
        (w["ap_convlstm"], i)
        for i, w in enumerate(windows)
        if w["n_fire"] >= MIN_WINDOW_FIRE_PIXELS and np.isfinite(w["ap_convlstm"])
    ]
    candidates.sort()
    for q, label in ((0.9, "AP du ConvLSTM au 90e centile"), (0.5, "AP médian"),
                     (0.1, "AP au 10e centile")):  # fmt: skip
        j = candidates[int(q * (len(candidates) - 1))][1]
        if all(j != c[1] for c in chosen):
            chosen.append((label, j, Path(pair.unet.files[windows[j]["fire"]]).stem))
    print(
        f"{len(candidates)} windows with >= {MIN_WINDOW_FIRE_PIXELS} fire pixels on the target day"
    )
    return chosen


def examples_figure(scored: dict) -> None:
    pair, device = scored["pair"], scored["device"]
    conv = scored["models"]["convlstm"][0]
    predict = model_predict(conv, "convlstm", device)
    fire_channel = scored["models"]["unet"][1].fire_channel
    saved = torch.load(CHECKPOINTS["convlstm"], map_location="cpu", weights_only=True)
    temperature, bias = float(saved["temperature"]), float(saved["bias"])  # fitted on val 2020
    chosen = pick_examples(scored)
    panels = []
    for reason, i, stem in chosen:
        _, _, target, valid, x5 = pair[i]
        fire, t = pair.unet.windows[i]
        prev = x5[-1, fire_channel] > 0
        true_next = (target > 0) & valid
        logits = predict(torch.from_numpy(x5)[None])[0].astype(np.float64)
        prob = np.where(valid, apply_affine(logits, temperature, bias), np.nan)
        rows, cols = np.where(prev | true_next | (np.nan_to_num(prob) > 0.1))
        pad = 12
        sl = (
            slice(max(rows.min() - pad, 0), min(rows.max() + pad + 1, prob.shape[0])),
            slice(max(cols.min() - pad, 0), min(cols.max() + pad + 1, prob.shape[1])),
        )
        panels.append((reason, stem, i, t, fire, prev, true_next, prob, valid, sl))
    ratios = [
        float(np.clip((p[9][0].stop - p[9][0].start) / (p[9][1].stop - p[9][1].start), 0.6, 1.6))
        for p in panels
    ]
    fig = plt.figure(figsize=(11, 3.4 * sum(ratios) / len(ratios) * len(panels) / 1.2 + 0.6))
    grid = fig.add_gridspec(
        len(panels), 4, width_ratios=[1, 1, 1, 0.045], height_ratios=ratios, wspace=0.08, hspace=0.3
    )
    fire_cmap = ListedColormap(["#eeeeee", "#d73027"])
    im = None
    for r, (reason, stem, i, t, fire, prev, true_next, prob, valid, sl) in enumerate(panels):
        days = fire_dates(pair.unet.files[fire])
        ap = scored["windows"][i]["ap_convlstm"]
        shown = np.where(valid[sl], 1, np.nan)
        axes = [fig.add_subplot(grid[r, c]) for c in range(3)]
        for ax, image, title in (
            (axes[0], prev[sl] * shown, f"Feu au jour t ({days[t - 1]})"),
            (axes[1], true_next[sl] * shown, f"Feu réel au jour t+1 ({days[t]})"),
        ):
            ax.imshow(image, cmap=fire_cmap, vmin=0, vmax=1, interpolation="nearest")
            ax.set_title(title, fontsize=8.5, color=INK, loc="left")
        im = axes[2].imshow(
            prob[sl], cmap="viridis", norm=LogNorm(vmin=1e-3, vmax=1), interpolation="nearest"
        )
        axes[2].contour(true_next[sl], levels=[0.5], colors="#d73027", linewidths=0.9)
        axes[2].set_title(f"ConvLSTM, probabilité en t+1 (AP {fr(ap, 2)})", fontsize=8.5,
                          color=INK, loc="left")  # fmt: skip
        axes[0].set_ylabel(f"{stem}\n{reason}", fontsize=8, color=INK_SECONDARY)
        for ax in axes:
            ax.set_xticks([])
            ax.set_yticks([])
    cax = fig.add_subplot(grid[:, 3])
    fig.colorbar(im, cax=cax).ax.tick_params(labelsize=7)
    fig.text(
        0.01, 0.003,
        "Un pixel = 375 m. Contour rouge : feu réel de t+1. Probabilités calibrées (température "
        f"{fr(temperature, 2)}, biais {fr(bias, 2)}, ajustés sur la validation 2020), "
        "échelle de couleur logarithmique de 0,001 à 1.",
        fontsize=8, color=INK_SECONDARY,
    )  # fmt: skip
    fig.subplots_adjust(left=0.07, right=0.95, top=0.96, bottom=0.04)
    path = FIGURES / "fold1_examples.png"
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"-> {path}")
    for reason, i, stem in chosen:
        fire, t = pair.unet.windows[i]
        print(f"  {stem} {fire_dates(pair.unet.files[fire])[t]} ({reason}), "
              f"AP {scored['windows'][i]['ap_convlstm']:.3f}, "
              f"{scored['windows'][i]['n_fire']} fire pixels")  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--steps", nargs="+", default=["results", "curves", "bars", "bootstrap", "examples"],
        choices=["results", "curves", "bars", "bootstrap", "examples"],
    )  # fmt: skip
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()
    FIGURES.mkdir(parents=True, exist_ok=True)

    rows = results_table()
    if "curves" in args.steps:
        curves_figure()
    if "bars" in args.steps:
        bars_figure(rows)
    if {"bootstrap", "examples"} & set(args.steps):
        scored = run_test_fires(resolve_device(args.device))
        if "bootstrap" in args.steps:
            bootstrap(scored)
        if "examples" in args.steps:
            examples_figure(scored)


if __name__ == "__main__":
    main()
