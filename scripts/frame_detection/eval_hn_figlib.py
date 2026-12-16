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

Several checkpoints: run predict_figlib.py on val only for each, choose on val, then test only
the chosen one:
    python scripts/frame_detection/eval_hn_figlib.py --select-on-val ep1=<dir1> ep20=<dir2> \\
        --out data/interim/frame_detection/hn_ia_val_choice.json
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


def select_on_val(base_val, cand_vals: dict, k: int, n: int, base_tau: float) -> dict:
    """Pick one fine-tuned checkpoint on val only, before any test inference.

    Each candidate gets the highest threshold reaching the baseline's val frame recall; the one
    with the fewest false alarms per camera-day on val wins (ties: the first given).
    """
    from emberwatch.frame_detection.figlib_analysis import operating_point, threshold_for_recall

    target = operating_point(base_val, k, n, base_tau)["recall"]
    rows = {}
    for label, frames in cand_vals.items():
        tau = threshold_for_recall(frames, k, n, target)
        rows[label] = None if tau is None else operating_point(frames, k, n, tau)
    reachable = {lab: r for lab, r in rows.items() if r is not None}
    if not reachable:
        raise ValueError("no candidate reaches the baseline recall on val")
    best = min(reachable, key=lambda lab: reachable[lab]["false_alarms_per_camera_day"])
    return {"target_val_recall": target, "val": rows, "chosen": best}


def main_select(argv: list[str]) -> int:
    """`--select-on-val LABEL=DIR ...`: choose the checkpoint on val, write the choice."""
    from emberwatch.frame_detection.figlib_predictions import load_detections

    parser = argparse.ArgumentParser(description=select_on_val.__doc__.splitlines()[0])
    parser.add_argument("--select-on-val", nargs="+", required=True, metavar="LABEL=DIR")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    cands = {}
    for item in args.select_on_val:
        label, _, root = item.partition("=")
        cands[label] = load_detections(Path(root) / "figlib_detections_val.csv")
    base_val = load_detections(args.baseline / "figlib_detections_val.csv")
    report = select_on_val(base_val, cands, selection["k"], selection["n"], selection["threshold"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for label, r in report["val"].items():
        fa = "unreachable" if r is None else f"{r['false_alarms_per_camera_day']:.1f} FA/camera-day"
        print(f"{label}: val {fa}")
    print(f"chosen on val: {report['chosen']} -> {args.out}")
    return 0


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
    if "--select-on-val" in sys.argv[1:]:
        raise SystemExit(main_select(sys.argv[1:]))
    raise SystemExit(main())
