"""Compare a fine-tuned detector with the M2 baseline on FIgLib test, at equal recall (lot 2.8).

Both models use the same rule (k of n from persistence_selection.json, 2 of 5). The baseline
keeps its threshold chosen on val; the candidate gets, on val only, the highest threshold that
reaches the baseline's frame recall on val. Both thresholds are then frozen and applied to
test: false alarms per camera-day, frame precision / recall, detected sequences, median delay.
The -30 % target of the specification is checked on the false alarms per camera-day.

Example:
    python scripts/frame_detection/predict_figlib.py --split val test \\
        --weights runs/frame_detection/<run>/weights/best.pt \\
        --out data/interim/frame_detection/<run>
    python scripts/frame_detection/eval_hn_figlib.py --candidate data/interim/frame_detection/<run>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_BASELINE = Path("data/interim/frame_detection")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
TARGET_REDUCTION = 0.30


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--candidate", type=Path, required=True, help="Its detection caches.")
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--label", default="candidate", help="Name of the candidate model.")
    parser.add_argument("--out", type=Path, help="Report JSON (default: <candidate>/eval_hn.json).")
    return parser.parse_args(argv)


def compare(base_val, base_test, cand_val, cand_test, k: int, n: int, base_tau: float) -> dict:
    from emberwatch.frame_detection.figlib_analysis import operating_point, threshold_for_recall

    base_on_val = operating_point(base_val, k, n, base_tau)
    cand_tau = threshold_for_recall(cand_val, k, n, base_on_val["recall"])
    if cand_tau is None:
        raise ValueError("the candidate never reaches the baseline recall on val")
    base = {"val": base_on_val, "test": operating_point(base_test, k, n, base_tau)}
    cand = {
        "val": operating_point(cand_val, k, n, cand_tau),
        "test": operating_point(cand_test, k, n, cand_tau),
    }
    reference = base["test"]["false_alarms_per_camera_day"]
    reduction = 1 - cand["test"]["false_alarms_per_camera_day"] / reference if reference else None
    return {
        "rule": {"k": k, "n": n},
        "target_val_recall": base_on_val["recall"],
        "baseline": base,
        "candidate": cand,
        "fa_reduction_on_test": reduction,
        "target_reduction": TARGET_REDUCTION,
        "target_met": reduction is not None and reduction >= TARGET_REDUCTION,
    }


def main(argv: list[str] | None = None) -> int:
    from emberwatch.frame_detection.figlib_predictions import load_detections

    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    k, n, tau = selection["k"], selection["n"], selection["threshold"]
    caches = {
        (who, split): load_detections(root / f"figlib_detections_{split}.csv")
        for who, root in (("base", args.baseline), ("cand", args.candidate))
        for split in ("val", "test")
    }
    base_val, base_test = caches["base", "val"], caches["base", "test"]
    report = compare(base_val, base_test, caches["cand", "val"], caches["cand", "test"], k, n, tau)
    report["label"] = args.label
    out = args.out or args.candidate / "eval_hn.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for who in ("baseline", "candidate"):
        t = report[who]["test"]
        print(
            f"{who}: threshold {t['threshold']:.4f}, test FA/camera-day "
            f"{t['false_alarms_per_camera_day']:.1f}, recall {t['recall']:.3f}, "
            f"precision {t['precision']:.3f}, detected {t['detection_rate']:.1%}, "
            f"median delay {t['median_delay_min']:.1f} min"
        )
    print(f"FA reduction on test: {report['fa_reduction_on_test']:.1%} (target 30 %) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
