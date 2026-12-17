"""M4 comparison of four FIgLib detectors with member 1's exact protocol (M3 evaluation code).

The same protocol is applied to every model, from its I4 files on val and test:
- alert rule: 2 of the last 3 scores >= threshold (KOfNAlertRule), run separately before and
  after ignition (fresh start at ignition), as in member 1's `evaluate.py`, run unchanged;
- threshold: chosen on val only, the one of member 1's grid (0.05 to 0.95 by 0.05, then 0.97,
  0.98, 0.99) that maximises the sequence F1 (ties: the highest), as in his `train_m3.py`;
- false alarms per camera-day: alerts before ignition / camera time observed before ignition.

Models: member 1's ResNet-34 baseline and M3 (his I4 files), and M2 (YOLO + SAHI) with its
single-frame scores and with its 2-of-5 persistence scores. The 2-of-5 scores are rebuilt
from the single-frame I4 files with the k, n of persistence_selection.json; the 2-of-3 rule
on top of them applies persistence twice (reported for comparison only).

--check-metrics compares the thresholds and the "tuned" test metrics found here for the
baseline and M3 with member 1's metrics.json, which validates the script.

Example:
    python scripts/frame_detection/m4_protocol_compare.py \\
        --hadil-dir ../data/interim/hadil_m3 \\
        --check-metrics ../data/interim/hadil_m3/m3_t5_metrics.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DEFAULT_REF = "origin/feature/temporal-detection-m3"
DEFAULT_M2_DIR = Path("data/processed/frame_detection")
DEFAULT_SELECTION = DEFAULT_M2_DIR / "persistence_selection.json"
DEFAULT_OUT = DEFAULT_M2_DIR
# member 1's threshold grid (train_m3.THRESHOLDS)
GRID = np.round(np.r_[np.arange(0.05, 0.96, 0.05), 0.97, 0.98, 0.99], 2)
SEQUENCE_METRICS = (
    "precision",
    "recall",
    "f1",
    "false_alarm_sequences",
    "false_alarms_per_camera_day",
    "mean_time_to_detection_min",
    "median_time_to_detection_min",
)
TOLERANCE = 1e-9


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hadil-dir", type=Path, required=True, help="Member 1's I4 files.")
    parser.add_argument("--baseline-prefix", default="baseline_predictions")
    parser.add_argument("--m3-prefix", default="m3_t5_predictions")
    parser.add_argument("--m2-dir", type=Path, default=DEFAULT_M2_DIR)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--protocol-ref", default=DEFAULT_REF, help="Git ref of M3's code.")
    parser.add_argument("--protocol-file", type=Path, help="Use this evaluate.py instead.")
    parser.add_argument("--check-metrics", type=Path, help="Member 1's metrics.json.")
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def _sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def choose_threshold(protocol, val: pd.DataFrame, k: int, n: int) -> float:
    """Grid threshold with the best val sequence F1 (ties: the highest), as in train_m3."""
    f1 = {float(t): protocol.sequence_metrics(val, k, n, float(t))["f1"] for t in GRID}
    return max(f1, key=lambda t: (round(f1[t], 6), t))


def evaluate(protocol, frames: pd.DataFrame, threshold: float, k: int, n: int) -> dict:
    sequence = protocol.sequence_metrics(frames, k, n, threshold)
    frame = protocol.frame_metrics(frames["label"], frames["score"], threshold)
    out = {m: float(sequence[m]) for m in SEQUENCE_METRICS}
    out["sequences"] = int(sequence["sequences"])
    out["detected_sequences"] = int(round(sequence["recall"] * sequence["sequences"]))
    out["frame_auc"] = float(frame["auc"])
    out["frame_precision"] = float(frame["precision"])
    out["frame_recall"] = float(frame["recall"])
    return out


def two_of_five(frames: pd.DataFrame, k: int, n: int) -> pd.DataFrame:
    """M2 persistence scores rebuilt from its single-frame scores (k-th largest of the last n)."""
    from emberwatch.frame_detection.persistence_baseline import add_persistence

    out = add_persistence(frames, k, n)
    return out.assign(score=out["persistence_score"]).drop(columns="persistence_score")


def check_against(report: dict, metrics: dict) -> list[str]:
    """Differences between this run and member 1's metrics.json (empty: identical)."""
    problems = []
    for name, key in (("baseline ResNet-34", "baseline"), ("M3", "m3")):
        mine, his = report["models"][name], metrics[key]
        if abs(mine["threshold"] - his["tuned_threshold"]) > TOLERANCE:
            problems.append(f"{name}: threshold {mine['threshold']} vs {his['tuned_threshold']}")
        tuned = his["test"]["tuned"]
        expected = {m: tuned["sequence"][m] for m in SEQUENCE_METRICS}
        expected["frame_auc"] = tuned["frame"]["auc"]
        for metric, value in expected.items():
            got = mine["test"][metric]
            if not (abs(got - value) <= TOLERANCE or (np.isnan(got) and np.isnan(value))):
                problems.append(f"{name}: test {metric} {got} vs {value}")
    return problems


def _fmt(value, digits: int = 3) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def markdown(report: dict) -> str:
    lines = [
        "# M4: four detectors on FIgLib test with the M3 evaluation protocol",
        "",
        f"- Protocol code: `{report['protocol_source']}` (run unchanged, SHA-256 of the file "
        f"`{report['protocol_sha256']}`)",
        f"- Alert rule: {report['k']} of the last {report['n']} scores >= threshold, run "
        "separately before and after ignition (fresh start at ignition)",
        "- Threshold: chosen on val only on member 1's grid (0.05 to 0.95 by 0.05, 0.97, 0.98, "
        "0.99), max sequence F1, ties -> highest",
        f"- Test: {report['test_sequences']} sequences, {report['test_frames']} frames per model",
        f"- Check against member 1's metrics.json: {report['check']}",
        "",
        "| Model | `model_version` | Threshold (val) | Detected seq. | Precision seq. "
        "| Recall seq. | F1 seq. | FA seq. | FA / camera-day | Mean TTD (min) "
        "| Median TTD (min) | Frame AUC |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, row in report["models"].items():
        m = row["test"]
        lines.append(
            f"| {name} | `{row['model_version']}` | {row['threshold']:.2f} "
            f"| {m['detected_sequences']} / {m['sequences']} | {_fmt(m['precision'])} "
            f"| {_fmt(m['recall'])} | {_fmt(m['f1'])} | {int(m['false_alarm_sequences'])} "
            f"| {_fmt(m['false_alarms_per_camera_day'], 1)} "
            f"| {_fmt(m['mean_time_to_detection_min'], 2)} "
            f"| {_fmt(m['median_time_to_detection_min'], 2)} | {_fmt(m['frame_auc'])} |"
        )
    lines += [
        "",
        "TTD: time to detection, minutes from the labelled ignition to the first alert after it,",
        "over detected sequences only. M2 2 of 5: the 2-of-3 rule runs on scores that already",
        "carry a 2-of-5 persistence (double persistence), comparison only. Frame AUC does not",
        "depend on the threshold; for M2 2 of 5 it is the AUC of the persistence score.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    m3_protocol = _sibling("m3_protocol_figlib")
    from emberwatch.frame_detection.figlib_predictions import file_sha256
    from emberwatch.frame_detection.model_comparison import read_i4

    protocol, protocol_file = m3_protocol.load_protocol(args.protocol_ref, args.protocol_file)
    source = (
        str(args.protocol_file)
        if args.protocol_file
        else f"{args.protocol_ref}:{m3_protocol.PROTOCOL_PATH}"
    )
    selection = json.loads(args.selection.read_text(encoding="utf-8"))

    files = {
        "baseline ResNet-34": {
            s: args.hadil_dir / f"{args.baseline_prefix}_{s}.csv" for s in ("val", "test")
        },
        "M3": {s: args.hadil_dir / f"{args.m3_prefix}_{s}.csv" for s in ("val", "test")},
        "M2 single frame": {
            s: args.m2_dir / f"frame_predictions_frame_{s}.csv" for s in ("val", "test")
        },
    }
    data = {name: {s: read_i4(p) for s, p in paths.items()} for name, paths in files.items()}
    m2_label = f"M2 {selection['k']} of {selection['n']} (double)"
    data[m2_label] = {
        s: two_of_five(frames, selection["k"], selection["n"])
        for s, frames in data["M2 single frame"].items()
    }
    files[m2_label] = files["M2 single frame"]

    keys = ["sequence_id", "offset_s"]
    reference = data["M2 single frame"]
    for name, splits in data.items():
        for split, frames in splits.items():
            same = (
                frames[keys]
                .sort_values(keys, ignore_index=True)
                .equals(reference[split][keys].sort_values(keys, ignore_index=True))
            )
            if not same:
                print(f"{name} {split}: not the same frames as M2", file=sys.stderr)
                return 1

    report = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol_source": source,
        "protocol_sha256": file_sha256(protocol_file),
        "k": args.k,
        "n": args.n,
        "grid": [float(t) for t in GRID],
        "test_sequences": int(reference["test"]["sequence_id"].nunique()),
        "test_frames": int(len(reference["test"])),
        "models": {},
    }
    for name, splits in data.items():
        threshold = choose_threshold(protocol, splits["val"], args.k, args.n)
        report["models"][name] = {
            "model_version": str(splits["test"]["model_version"].iloc[0])
            if name != m2_label
            else f"{splits['test']['model_version'].iloc[0]} + {selection['k']} of "
            f"{selection['n']}",
            "files": {s: str(p) for s, p in files[name].items()},
            "sha256": {s: file_sha256(p) for s, p in files[name].items()},
            "threshold": threshold,
            "val": evaluate(protocol, splits["val"], threshold, args.k, args.n),
            "test": evaluate(protocol, splits["test"], threshold, args.k, args.n),
        }
        print(f"{name}: threshold {threshold:.2f}, test {report['models'][name]['test']}")

    report["check"] = "not run"
    if args.check_metrics is not None:
        problems = check_against(report, json.loads(args.check_metrics.read_text("utf-8")))
        report["check"] = (
            f"identical (thresholds and test 'tuned' metrics of the baseline and M3, "
            f"{args.check_metrics.name}, SHA-256 {file_sha256(args.check_metrics)})"
            if not problems
            else "DIFFERENT: " + "; ".join(problems)
        )
        print(f"check: {report['check']}")
        if problems:
            return 2

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "m4_protocol_comparison.json").write_text(
        json.dumps(report, indent=2, default=float) + "\n", encoding="utf-8", newline="\n"
    )
    (args.out / "m4_protocol_comparison.md").write_text(
        markdown(report), encoding="utf-8", newline="\n"
    )
    print(markdown(report))
    print(f"-> {args.out / 'm4_protocol_comparison.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
