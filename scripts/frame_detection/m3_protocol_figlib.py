"""Sequence metrics of M2 on FIgLib test with member 1's exact protocol (M3 evaluation code).

Member 1's `temporal_detection/evaluate.py` is not on this branch yet: it is read from his
branch with `git show` and run unchanged (or from --protocol-file). His protocol, applied to
I4 scores: the alert rule k of n (2 of 3) runs separately before and after ignition, starting
fresh at ignition; an alert before ignition is a false alarm; the time to detection is the
offset of the first alert after ignition. Sequence precision counts detected sequences as true
positives and sequences with a false alarm as false positives; recall is the detected share.

His code fixes the threshold at 0.5 (configs/temporal_detection/default.yaml). Here the
threshold is also chosen on val only, as the one that maximises his sequence F1 (ties: the
highest threshold, i.e. the fewest alerts), then frozen and applied to test.

Two score sets are evaluated:
- single frame (frame_predictions_frame_*.csv): the scores his rule is meant for;
- 2-of-5 persistence scores (as in frame_predictions.csv): his rule on top of them applies
  persistence twice; reported for comparison only.

Example:
    python scripts/frame_detection/m3_protocol_figlib.py
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_REF = "origin/feature/temporal-detection-baseline"
PROTOCOL_PATH = "src/emberwatch/temporal_detection/evaluate.py"
DEFAULT_DETECTIONS = Path("data/interim/frame_detection")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_OUT = Path("data/processed/frame_detection")
METRICS = (
    "precision",
    "recall",
    "f1",
    "false_alarm_sequences",
    "false_alarms_per_camera_day",
    "mean_time_to_detection_min",
    "median_time_to_detection_min",
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--protocol-ref", default=DEFAULT_REF, help="Git ref of M3's code.")
    parser.add_argument("--protocol-file", type=Path, help="Use this evaluate.py instead.")
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--k", type=int, default=2, help="M3 alert rule: k of n.")
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--fixed-threshold", type=float, default=0.5, help="M3's default.")
    return parser.parse_args(argv)


def load_protocol(ref: str, path: Path | None):
    """Import M3's evaluate.py from a file, or from a git ref without any checkout."""
    if path is None:
        source = subprocess.run(
            ["git", "show", f"{ref}:{PROTOCOL_PATH}"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout
        path = Path(tempfile.mkdtemp()) / "m3_evaluate.py"
        path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("m3_evaluate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, path


def candidate_thresholds(scores: pd.Series) -> np.ndarray:
    """Distinct positive scores (to 3 decimals): every place where a decision can change."""
    values = np.unique(np.round(scores[scores > 0].to_numpy(dtype=float), 3))
    return values[(values > 0) & (values <= 1)]


def choose_threshold(protocol, val: pd.DataFrame, k: int, n: int) -> tuple[float, dict]:
    """Threshold maximising M3's sequence F1 on val (ties: the highest threshold)."""
    best_t, best = None, None
    for t in candidate_thresholds(val["score"]):
        metrics = protocol.sequence_metrics(val, k=k, n=n, threshold=float(t))
        if best is None or metrics["f1"] >= best["f1"]:
            best_t, best = float(t), metrics
    if best_t is None:
        raise ValueError("no positive score on val")
    return best_t, best


def score_sets(detections: Path, selection: dict) -> dict[str, dict[str, pd.DataFrame]]:
    """Per split, the I4-like frames with the single-frame and the 2-of-5 scores."""
    from emberwatch.frame_detection.figlib_predictions import load_detections
    from emberwatch.frame_detection.persistence_baseline import add_persistence

    sets: dict[str, dict[str, pd.DataFrame]] = {"single frame": {}, "2 of 5 (double)": {}}
    for split in ("val", "test"):
        frames = load_detections(detections / f"figlib_detections_{split}.csv")
        columns = ["sequence_id", "camera_id", "timestamp", "offset_s", "label"]
        sets["single frame"][split] = frames[[*columns, "score"]].copy()
        persistent = add_persistence(frames, selection["k"], selection["n"])
        sets["2 of 5 (double)"][split] = persistent[columns].assign(
            score=persistent["persistence_score"]
        )
    return sets


def _fmt(value: float, digits: int = 3) -> str:
    return "n/a" if value is None or np.isnan(value) else f"{value:.{digits}f}"


def markdown(report: dict) -> str:
    lines = [
        "# M2 on FIgLib test with the M3 evaluation protocol",
        "",
        f"- Protocol code: `{report['protocol_source']}` (run unchanged)",
        f"- Alert rule: {report['k']} of the last {report['n']} scores >= threshold, run "
        "separately before and after ignition (fresh start at ignition)",
        "- Threshold: chosen on val only (max sequence F1, ties -> highest), and M3's fixed "
        f"default {report['fixed_threshold']}",
        f"- Test: {report['test_sequences']} sequences",
        "",
        "| Scores | Threshold | Precision | Recall | F1 | FA sequences | FA / camera-day "
        "| Mean TTD (min) | Median TTD (min) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["results"]:
        m = row["test"]
        lines.append(
            f"| {row['scores']} | {row['threshold']:.3f} ({row['threshold_source']}) "
            f"| {_fmt(m['precision'])} | {_fmt(m['recall'])} | {_fmt(m['f1'])} "
            f"| {int(m['false_alarm_sequences'])} | {_fmt(m['false_alarms_per_camera_day'], 1)} "
            f"| {_fmt(m['mean_time_to_detection_min'], 2)} "
            f"| {_fmt(m['median_time_to_detection_min'], 2)} |"
        )
    lines += [
        "",
        "TTD: time to detection, minutes from the labelled ignition to the first alert after it,",
        "over detected sequences only. The 2-of-5 rows apply M3's 2-of-3 rule on scores that",
        "already carry a 2-of-5 persistence (double persistence): comparison only.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    protocol, protocol_file = load_protocol(args.protocol_ref, args.protocol_file)
    source = (
        str(args.protocol_file) if args.protocol_file else f"{args.protocol_ref}:{PROTOCOL_PATH}"
    )
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    sets = score_sets(args.detections, selection)

    results = []
    for name, splits in sets.items():
        chosen, val_metrics = choose_threshold(protocol, splits["val"], args.k, args.n)
        for threshold, origin in ((chosen, "val"), (args.fixed_threshold, "M3 default")):
            test = protocol.sequence_metrics(
                splits["test"], k=args.k, n=args.n, threshold=threshold
            )
            val = (
                val_metrics
                if origin == "val"
                else protocol.sequence_metrics(
                    splits["val"], k=args.k, n=args.n, threshold=threshold
                )
            )
            results.append(
                {
                    "scores": name,
                    "threshold": threshold,
                    "threshold_source": origin,
                    "val": {m: float(val[m]) for m in METRICS},
                    "test": {m: float(test[m]) for m in METRICS},
                }
            )
            print(f"{name}, threshold {threshold:.3f} ({origin}): test {results[-1]['test']}")

    report = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol_source": source,
        "protocol_sha256_of_file": _sha256(protocol_file),
        "k": args.k,
        "n": args.n,
        "fixed_threshold": args.fixed_threshold,
        "test_sequences": int(sets["single frame"]["test"]["sequence_id"].nunique()),
        "results": results,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "m3_protocol_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (args.out / "m3_protocol_report.md").write_text(markdown(report), encoding="utf-8")
    print(f"-> {args.out / 'm3_protocol_report.md'}")
    return 0


def _sha256(path: Path) -> str:
    from emberwatch.frame_detection.figlib_predictions import file_sha256

    return file_sha256(path)


if __name__ == "__main__":
    raise SystemExit(main())
