"""Work package 1.7: calibrated alert rule with hysteresis, operating points, trade-off curves.

Input: the I4 predictions of one or more models on val and test (one row per frame). For
each model:

1. a Platt calibrator is fitted on the val frames (`alert_rule.PlattCalibrator`); its effect
   is reported as the expected calibration error and the Brier score, before and after;
2. a grid of rules (k of n, `on` probability, `off` probability for the hysteresis) is run on
   the calibrated val scores, which gives the trade-off between false alarms per camera-day,
   share of fires detected and time to detection;
3. operating points are chosen on val only: the best sequence F1, and the most fires detected
   within a false-alarm budget (for example 2 or 5 per camera-day), ties broken by the
   earlier detection, then fewer false alarms, then the simpler rule;
4. each chosen rule is applied once to test, with 95 % bootstrap intervals over sequences,
   and also run continuously (one rule over the whole sequence, as live) to show what a
   latched false alarm costs at ignition.

Outputs in `--out`: `alert_rules.json` (the chosen rules and their val/test metrics, the
calibrators), `tradeoff_<model>_<split>.csv` (every rule of the grid), and with matplotlib
`tradeoff_detection.png` and `tradeoff_delay.png` (Pareto fronts on val and test).

Example:
    python -m emberwatch.temporal_detection.calibrate_alert_rule \\
        --model baseline results/baseline_val.csv results/baseline_test.csv \\
        --model m3_t5 results/m3_t5_val.csv results/m3_t5_test.csv \\
        --budgets 2 5 --out reports/temporal_detection/alert_rule
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.alert_rule import (
    AlertRuleConfig,
    HysteresisAlertRule,
    PlattCalibrator,
)
from emberwatch.temporal_detection.evaluate import (
    frame_metrics,
    metrics_from_table,
    negative_camera_days,
    sequence_table,
)

RULES = ((1, 1), (2, 3), (2, 4), (3, 4), (3, 5))
ON_PROBABILITIES = tuple(
    sorted({*np.round(np.arange(0.05, 0.951, 0.025), 3), 0.96, 0.97, 0.98, 0.99, 0.995})
)
# off = on - drop (clipped at 0): 0 is the plain k-of-n rule
OFF_DROPS = (0.0, 0.1, 0.2, 0.3)
BOOTSTRAP = 2000
WITHIN_MIN = 10  # "detected within 10 min of the first visible smoke"


def calibration_error(probabilities, labels, bins: int = 10) -> float:
    """Expected calibration error with equal-width bins."""
    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(labels, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    index = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    error = 0.0
    for b in range(bins):
        mask = index == b
        if mask.any():
            error += mask.mean() * abs(p[mask].mean() - y[mask].mean())
    return float(error)


def calibration_report(calibrator: PlattCalibrator, frames: pd.DataFrame) -> dict:
    raw, y = frames["score"].to_numpy(), frames["label"].to_numpy()
    cal = calibrator(raw)
    return {
        "ece_raw": round(calibration_error(raw, y), 4),
        "ece_calibrated": round(calibration_error(cal, y), 4),
        "brier_raw": round(float(np.mean((raw - y) ** 2)), 4),
        "brier_calibrated": round(float(np.mean((cal - y) ** 2)), 4),
        "frame_auc": round(frame_metrics(y, raw)["auc"], 4),  # unchanged by calibration
    }


def calibrated(frames: pd.DataFrame, calibrator: PlattCalibrator) -> pd.DataFrame:
    return frames.assign(score=calibrator(frames["score"].to_numpy()))


def rule_grid(
    rules=RULES, on_probabilities=ON_PROBABILITIES, off_drops=OFF_DROPS
) -> list[AlertRuleConfig]:
    """Rules on calibrated probabilities (the calibration is attached later)."""
    grid = []
    for k, n in rules:
        for on in on_probabilities:
            for drop in off_drops:
                off = None if drop == 0 else round(max(on - drop, 0.0), 3)
                grid.append(AlertRuleConfig(k, n, float(on), off))
    return grid


def _factory(config: AlertRuleConfig):
    off = config.on_probability if config.off_probability is None else config.off_probability
    return lambda: HysteresisAlertRule(config.k, config.n, config.on_probability, off, config.rearm)


def _metrics(table: pd.DataFrame, camera_days: float) -> dict:
    """`metrics_from_table` plus the share of fires detected within `WITHIN_MIN` minutes."""
    within = (table["time_to_detection_min"] <= WITHIN_MIN).mean() if len(table) else 0.0
    return {**metrics_from_table(table, camera_days), f"detected_within_{WITHIN_MIN}_min": within}


def evaluate_rule(
    frames: pd.DataFrame, config: AlertRuleConfig, camera_days: float, continuous: bool = False
) -> tuple[dict, pd.DataFrame]:
    """Metrics and per-sequence table of a rule on already calibrated scores."""
    table = sequence_table(frames, rule=_factory(config), continuous=continuous)
    return _metrics(table, camera_days), table


def _split_sequences(frames: pd.DataFrame) -> list[tuple[str, np.ndarray, np.ndarray, np.ndarray]]:
    """(sequence id, scores before ignition, scores from ignition, their offsets), sorted."""
    ordered = frames.sort_values(["sequence_id", "timestamp"])
    out = []
    for sequence_id, seq in ordered.groupby("sequence_id", sort=True):
        before = seq["offset_s"].to_numpy() < 0
        scores = seq["score"].to_numpy(dtype=float)
        out.append(
            (sequence_id, scores[before], scores[~before], seq["offset_s"].to_numpy()[~before])
        )
    return out


def _fast_table(sequences, config: AlertRuleConfig) -> pd.DataFrame:
    """`sequence_table` (restart at ignition) on pre-split arrays: same result, much faster."""
    make = _factory(config)
    rows = []
    for sequence_id, before, after, offsets in sequences:
        rule = make()
        false_alarms = sum(rule.update(s) for s in before.tolist())
        rule, delay = make(), np.nan
        for i, s in enumerate(after.tolist()):
            if rule.update(s):
                delay = offsets[i] / 60
                break
        rows.append((sequence_id, false_alarms, not np.isnan(delay), delay))
    return pd.DataFrame(
        rows, columns=["sequence_id", "false_alarms", "detected", "time_to_detection_min"]
    )


def sweep(frames: pd.DataFrame, grid: list[AlertRuleConfig]) -> pd.DataFrame:
    """One row per rule of the grid: the rule and its sequence metrics."""
    days = negative_camera_days(frames)
    sequences = _split_sequences(frames)
    rows = []
    for config in grid:
        metrics = _metrics(_fast_table(sequences, config), days)
        rows.append({"k": config.k, "n": config.n, "on": config.on_probability,
                     "off": config.off_probability, **metrics})  # fmt: skip
    return pd.DataFrame(rows)


def choose(curve: pd.DataFrame, objective: str, budget: float | None = None) -> pd.Series:
    """Operating point on val: `f1`, or `budget` (most fires within `budget` FA per day).

    Ties: earlier mean detection, then fewer false alarms, then the simpler rule (smaller n,
    no hysteresis), then the higher threshold.
    """
    table = curve.assign(
        _plain=curve["off"].isna(),
        _delay=curve["mean_time_to_detection_min"].fillna(np.inf),
    )
    if objective == "budget":
        table = table[table["false_alarms_per_camera_day"] <= budget]
        if table.empty:
            raise ValueError(f"no rule within {budget} false alarms per camera-day")
        first = "recall"
    elif objective == "f1":
        first = "f1"
    else:
        raise ValueError(objective)
    ranked = table.sort_values(
        [first, "_delay", "false_alarms", "n", "_plain", "on"],
        ascending=[False, True, True, True, False, False],
    )
    return ranked.iloc[0].drop(["_plain", "_delay"])


def bootstrap_intervals(
    table: pd.DataFrame, days_per_sequence: pd.Series, draws: int = BOOTSTRAP, seed: int = 0
) -> dict[str, list[float]]:
    """95 % intervals of recall, false alarms per camera-day and mean delay, over sequences."""
    rng = np.random.default_rng(seed)
    table = table.set_index("sequence_id")
    days = days_per_sequence.reindex(table.index).fillna(0).to_numpy()
    detected = table["detected"].to_numpy(dtype=float)
    alarms = table["false_alarms"].to_numpy(dtype=float)
    delays = table["time_to_detection_min"].to_numpy(dtype=float)
    stats = {"recall": [], "false_alarms_per_camera_day": [], "mean_time_to_detection_min": []}
    for _ in range(draws):
        pick = rng.integers(0, len(table), len(table))
        stats["recall"].append(detected[pick].mean())
        exposure = days[pick].sum()
        stats["false_alarms_per_camera_day"].append(alarms[pick].sum() / exposure)
        stats["mean_time_to_detection_min"].append(np.nanmean(delays[pick]))
    return {k: [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]
            for k, v in stats.items()}  # fmt: skip


def days_per_sequence(frames: pd.DataFrame) -> pd.Series:
    return pd.Series({sid: negative_camera_days(seq) for sid, seq in frames.groupby("sequence_id")})


def pareto(curve: pd.DataFrame, x: str, y: str, maximise_y: bool) -> pd.DataFrame:
    """Rules not beaten on both axes (fewer false alarms and better y)."""
    points = curve.dropna(subset=[y]).sort_values([x, y], ascending=[True, not maximise_y])
    front, best = [], -np.inf if maximise_y else np.inf
    for _, row in points.iterrows():
        better = row[y] > best if maximise_y else row[y] < best
        if better:
            front.append(row)
            best = row[y]
    return pd.DataFrame(front)


def _round(metrics: dict) -> dict:
    return {k: round(float(v), 4) if isinstance(v, float | np.floating) else v
            for k, v in metrics.items()}  # fmt: skip


def run_model(name: str, val: pd.DataFrame, test: pd.DataFrame, budgets, out: Path) -> dict:
    calibrator = PlattCalibrator.fit(val["score"], val["label"])
    cal_val, cal_test = calibrated(val, calibrator), calibrated(test, calibrator)
    grid = rule_grid()
    curves = {"val": sweep(cal_val, grid), "test": sweep(cal_test, grid)}
    for split, curve in curves.items():
        curve.to_csv(out / f"tradeoff_{name}_{split}.csv", index=False)

    days = {"val": negative_camera_days(cal_val), "test": negative_camera_days(cal_test)}
    per_sequence = days_per_sequence(cal_test)
    points = {"best_f1": choose(curves["val"], "f1")}
    for budget in budgets:
        try:
            points[f"fa_le_{budget:g}_per_day"] = choose(curves["val"], "budget", budget)
        except ValueError:
            continue
    chosen = {}
    for label, row in points.items():
        off = None if pd.isna(row["off"]) else float(row["off"])
        config = AlertRuleConfig(
            int(row["k"]), int(row["n"]), float(row["on"]), off,
            calibration_a=calibrator.a, calibration_b=calibrator.b,
        )  # fmt: skip
        val_metrics, _ = evaluate_rule(cal_val, config, days["val"])
        test_metrics, test_table = evaluate_rule(cal_test, config, days["test"])
        live_metrics, _ = evaluate_rule(cal_test, config, days["test"], continuous=True)
        chosen[label] = {
            "rule": asdict(config),
            "raw_on_threshold": round(calibrator.raw_threshold(config.on_probability), 5),
            "val": _round(val_metrics),
            "test": _round(test_metrics),
            "test_95ci": bootstrap_intervals(test_table, per_sequence),
            "test_continuous": _round(live_metrics),
        }
    return {
        "calibrator": {"a": round(calibrator.a, 5), "b": round(calibrator.b, 5)},
        "calibration": {
            "val": calibration_report(calibrator, val),
            "test": calibration_report(calibrator, test),
        },
        "negative_camera_days": {k: round(v, 3) for k, v in days.items()},
        "grid_size": len(grid),
        "operating_points": chosen,
    }


COLORS = {0: "#257de0", 1: "#f47230", 2: "#00b894", 3: "#f2a600"}  # categorical slots, in order
# The figures go into the French report: labels in French, model names as in the report.
MODEL_LABELS = {"baseline": "référence (image seule)", "m3_t5": "M3, 5 images"}
SPLIT_LABELS = {"val": "validation", "test": "test"}


def plot_fronts(out: Path, curves: dict[str, dict[str, pd.DataFrame]], report: dict) -> list[Path]:
    """Pareto fronts on val and test: detection and mean delay against false alarms per day."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#999999", "axes.labelcolor": "#191919",
                         "xtick.color": "#666666", "ytick.color": "#666666"})  # fmt: skip
    figures = []
    specs = [
        ("detection", "recall", True, "Feux détectés (part des séquences)"),
        (
            "within_10min",
            f"detected_within_{WITHIN_MIN}_min",
            True,
            f"Feux détectés en {WITHIN_MIN} min au plus",
        ),
    ]
    for tag, column, maximise, ylabel in specs:
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
        for ax, split in zip(axes, ("val", "test"), strict=True):
            for i, (model, by_split) in enumerate(curves.items()):
                front = pareto(by_split[split], "false_alarms_per_camera_day", column, maximise)
                ax.step(front["false_alarms_per_camera_day"], front[column], where="post",
                        color=COLORS[i], linewidth=2,
                        label=MODEL_LABELS.get(model, model))  # fmt: skip
                for label, point in report[model]["operating_points"].items():
                    if label == "best_f1":
                        continue
                    m = point[split]
                    ax.plot(
                        m["false_alarms_per_camera_day"], m[column], "o", markersize=8,
                        color=COLORS[i], markeredgecolor="white", markeredgewidth=2,
                    )  # fmt: skip
            ax.set_title(SPLIT_LABELS[split], color="#191919")
            ax.set_xlabel("Fausses alarmes par jour-caméra")
            ax.set_xlim(-0.3, 15)
            ax.set_ylim(0, 1.02)
            ax.grid(color="#e5e5e5", linewidth=0.8)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        axes[0].set_ylabel(ylabel)
        axes[0].legend(frameon=False)
        # No title: the caption in the report says what the lines and dots are.
        fig.tight_layout()
        path = out / f"tradeoff_{tag}.png"
        fig.savefig(path, dpi=150, facecolor="white")
        plt.close(fig)
        figures.append(path)
    return figures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--model", nargs=3, action="append", required=True,
        metavar=("NAME", "VAL_CSV", "TEST_CSV"), help="I4 predictions of one model.",
    )  # fmt: skip
    parser.add_argument("--budgets", type=float, nargs="*", default=[2.0, 5.0])
    parser.add_argument("--out", type=Path, default=Path("reports/temporal_detection/alert_rule"))
    parser.add_argument("--no-plots", action="store_true")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    report, curves = {}, {}
    for name, val_path, test_path in args.model:
        val, test = pd.read_csv(val_path), pd.read_csv(test_path)
        print(
            f"{name}: calibrating on {len(val)} val frames, sweeping the rule grid...", flush=True
        )
        report[name] = run_model(name, val, test, args.budgets, args.out)
        curves[name] = {
            split: pd.read_csv(args.out / f"tradeoff_{name}_{split}.csv")
            for split in ("val", "test")
        }
        for label, point in report[name]["operating_points"].items():
            rule, v, t = point["rule"], point["val"], point["test"]
            print(
                f"  {label:>16}: {rule['k']} of {rule['n']}, on {rule['on_probability']}, "
                f"off {rule['off_probability']} | val {v['recall']:.3f} detected, "
                f"{v['false_alarms_per_camera_day']:.1f} FA/day | test {t['recall']:.3f} "
                f"detected, {t['false_alarms_per_camera_day']:.1f} FA/day, "
                f"{t['mean_time_to_detection_min']:.1f} min"
            )
    path = args.out / "alert_rules.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {path}")
    if not args.no_plots:
        try:
            for figure in plot_fronts(args.out, curves, report):
                print(f"Figure: {figure}")
        except ModuleNotFoundError:
            print("matplotlib not installed: figures skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
