"""Compare the M2 baseline (I4) with the M3 predictions of member 1 on FIgLib test.

Thresholds are fixed before reading test: M2 uses the threshold of persistence_selection.json
(chosen on val); M3 uses --m3-threshold, or the best frame F1 on its val predictions
(--m3-val, the predictions_val.csv written by train_m3.py). Writes a JSON report and a Markdown
table (not in Git under data/; copy the table into the reports by hand).

Example (when member 1's file arrives):
    python scripts/frame_detection/compare_m2_m3.py \\
        --m3 data/processed/temporal_detection/predictions_test.csv \\
        --m3-val data/processed/temporal_detection/predictions_val.csv --m3-k 2 --m3-n 3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

DEFAULT_M2 = Path("data/processed/frame_detection/frame_predictions.csv")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_OUT = Path("data/processed/frame_detection/comparison_m2_m3")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--m2", type=Path, default=DEFAULT_M2, help="M2 I4 file (test).")
    parser.add_argument("--m2-selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--m3", type=Path, required=True, help="M3 I4 file (test).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--m3-val", type=Path, help="M3 predictions on val, to set its threshold.")
    group.add_argument("--m3-threshold", type=float, help="M3 threshold fixed beforehand.")
    parser.add_argument("--m3-k", type=int, default=1, help="k of a k-of-n rule on M3 scores.")
    parser.add_argument("--m3-n", type=int, default=1)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fmt(value) -> str:
    if value is None or value != value:  # NaN
        return "-"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


ROWS = (
    ("precision", "Précision (image)"),
    ("recall", "Rappel (image)"),
    ("f1", "F1 (image)"),
    ("average_precision", "AP (image)"),
    ("detection_rate", "Séquences détectées"),
    ("false_alarm_rate", "Séquences avec fausse alerte"),
    ("false_alarms_per_camera_day", "Fausses alertes / caméra-jour"),
    ("median_delay_min", "Délai médian (min)"),
    ("n_frames", "Images"),
    ("n_sequences", "Séquences"),
)


def markdown(report: dict) -> str:
    m2, m3 = report["models"]["m2"], report["models"]["m3"]
    lines = [
        f"Images communes : {report['common']['n_frames']} "
        f"({report['common']['n_sequences']} séquences).",
        "",
        f"| Métrique (images communes) | M2 `{m2['model_version']}` | M3 `{m3['model_version']}` |",
        "|---|---|---|",
    ]
    for key, label in ROWS:
        lines.append(f"| {label} | {_fmt(m2['common'][key])} | {_fmt(m3['common'][key])} |")
    eq = report["equal_recall"]
    lines += [
        "",
        f"À rappel égal (rappel image de M2 sur test : {_fmt(eq['recall'])}), fausses alertes "
        f"par caméra-jour : M2 {_fmt(eq['m2'])}, M3 {_fmt(eq['m3'])} (analyse sur test, pas un "
        "choix de seuil).",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from emberwatch.frame_detection.model_comparison import (
        common_frames,
        evaluate_scores,
        false_alarms_at_recall,
        read_i4,
        recall_false_alarm_curve,
        threshold_on_val,
    )

    args = parse_args(argv)
    selection = json.loads(args.m2_selection.read_text(encoding="utf-8"))
    m2_all, m3_all = read_i4(args.m2), read_i4(args.m3)
    if args.m3_val is not None:
        m3_tau = threshold_on_val(read_i4(args.m3_val), args.m3_k, args.m3_n)
        m3_tau_source = f"best frame F1 on {args.m3_val.name}"
    else:
        m3_tau, m3_tau_source = args.m3_threshold, "--m3-threshold"
    m2_tau = float(selection["threshold"])
    m2_c, m3_c = common_frames(m2_all, m3_all)
    if m2_c.empty:
        print("no common frames between the two files", file=sys.stderr)
        return 1
    if not (m2_c["label"].to_numpy() == m3_c["label"].to_numpy()).all():
        print("the two files disagree on some labels", file=sys.stderr)
        return 1

    # M2's score is already its 2-of-5 persistence score: no rule on top (k = n = 1)
    models = {
        "m2": (
            m2_all,
            m2_c,
            m2_tau,
            1,
            1,
            f"persistence_selection.json (val), rule "
            f"{selection['k']} of {selection['n']} inside the score",
        ),
        "m3": (m3_all, m3_c, m3_tau, args.m3_k, args.m3_n, m3_tau_source),
    }
    report = {
        "common": {"n_frames": int(len(m2_c)), "n_sequences": int(m2_c["sequence_id"].nunique())},
        "models": {},
    }
    curves = {}
    for name, (own, common, tau, k, n, source) in models.items():
        report["models"][name] = {
            "model_version": own["model_version"].iloc[0],
            "file_sha256": _sha256(args.m2 if name == "m2" else args.m3),
            "threshold_source": source,
            "common": evaluate_scores(common, tau, k, n),
            "own_frames": evaluate_scores(own, tau, k, n),
        }
        curves[name] = recall_false_alarm_curve(common, k, n)
    recall = report["models"]["m2"]["common"]["recall"]
    report["equal_recall"] = {
        "recall": recall,
        "m2": false_alarms_at_recall(curves["m2"], recall),
        "m3": false_alarms_at_recall(curves["m3"], recall),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "comparison.json").write_text(
        json.dumps(report, indent=2, default=float), encoding="utf-8", newline="\n"
    )
    for name, curve in curves.items():
        curve.to_csv(args.out / f"curve_{name}.csv", index=False, lineterminator="\n")
    text = markdown(report)
    (args.out / "comparison.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
