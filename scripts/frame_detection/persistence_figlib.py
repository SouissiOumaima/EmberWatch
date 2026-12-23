"""YOLO + persistence baseline on FIgLib: choose k, n, tau on val, evaluate on test, export I4.

Reads the detection caches of predict_figlib.py. The k-of-n parameters and the threshold are
chosen on val only (frame-level F1) and written to `persistence_selection.json` before the test
cache is opened. Only rules with k >= --min-k (default 2) can be chosen: the specification
defines persistence as smoke detected in k of the last n frames, which a single frame (k = 1)
does not satisfy. The best rule without that constraint is still reported, marked as discarded.
Test metrics are frame-level precision / recall / F1 / AP (work package 2.2)
and per-sequence false alarms, detection rate and delay, for the single-frame detector and for
the persistence rule, on all test sequences and on the unseen-camera subset. The I4 file has
one row per test frame with the persistence score; its SHA-256 and `model_version` are in the
report.

Example:
    python scripts/frame_detection/persistence_figlib.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DETECTIONS = Path("data/interim/frame_detection")
DEFAULT_SPLITS = Path("contracts/figlib_splits.csv")
DEFAULT_OUT = Path("data/processed/frame_detection")
MODEL_NAME = "yolo-smoke-sahi"
MODEL_VERSION = "0.1"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--splits", type=Path, default=DEFAULT_SPLITS, help="I1 split file.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--max-n", type=int, default=5, help="Largest window n of the grid.")
    parser.add_argument(
        "--min-k",
        type=int,
        default=2,
        help="Smallest k that can be chosen (2: detected in at least 2 of the last n frames).",
    )
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="Run although sequences of val or test are missing (report marked PRELIMINARY).",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.min_k <= args.max_n:
        parser.error("--min-k must be between 1 and --max-n")
    return args


def _coverage(detections, splits, split: str) -> list[str]:
    wanted = set(splits.loc[splits["split"] == split, "sequence_id"])
    return sorted(wanted - set(detections["sequence_id"]))


def _fmt(value: float) -> str:
    return "n/a" if value != value else f"{value:.3f}"  # NaN check


def _notes(selection, unconstrained, min_k: int) -> list[str]:
    notes = []
    if unconstrained != selection:
        notes.append(
            f"Without the k >= {min_k} constraint, val selects k = {unconstrained.k}, "
            f"n = {unconstrained.n}, threshold = {unconstrained.threshold:.4f} (rows marked "
            "'discarded'). That rule only stretches single detections in time and does not match"
            " the specification's definition of persistence (smoke detected in k of the last n"
            " frames), so it was discarded. The k >= 2 restriction was decided after the test"
            " results of that rule had been seen: the selection still uses val only, but the test"
            " set is not blind to the choice of grid. Both results are shown."
        )
    notes += [
        "Position consistency between frames is not implemented: the persistence score uses the"
        " highest box confidence of each frame, wherever the box is, so detections at different"
        " places in the window count as persistent (limit).",
        "Frame labels follow FIgLib's offset (label 1 from offset_s >= 0). Smoke is often not"
        " visible in the first minutes after ignition, so some frames counted as positives show"
        " no smoke: frame recall is underestimated, and delays are measured from ignition, not"
        " from the first visible smoke.",
    ]
    return notes


def _markdown(report: dict) -> str:
    sel, single = report["selection"], report["single_frame"]
    lines = [
        "# FIgLib YOLO + persistence baseline (work package 2.4, I4)",
        "",
        f"Generated {report['generated_at']}."
        + (" **PRELIMINARY: incomplete data.**" if report["incomplete"] else ""),
        "",
        f"- I4 file: `{report['i4']['path']}`, {report['i4']['rows']} rows",
        f"- SHA-256: `{report['i4']['sha256']}`",
        f"- model_version: `{report['i4']['model_version']}`",
        f"- weights SHA-256: `{report['weights_sha256']}`",
        f"- k-of-n chosen on val (frame F1, k >= {report['min_k']}): k = {sel['k']}, "
        f"n = {sel['n']}, threshold = {sel['threshold']:.4f} (val F1 {sel['val_f1']:.3f})",
        f"- single frame (k = n = 1) threshold on val: {single['threshold']:.4f} "
        f"(val F1 {single['val_f1']:.3f})",
        *(
            [
                f"- best rule over all k on val (discarded, not exported): "
                f"k = {report['unconstrained_selection']['k']}, "
                f"n = {report['unconstrained_selection']['n']}, "
                f"threshold = {report['unconstrained_selection']['threshold']:.4f} "
                f"(val F1 {report['unconstrained_selection']['val_f1']:.3f})"
            ]
            if report["unconstrained_discarded"]
            else []
        ),
        "",
        "| Test subset | Rule | Precision | Recall | F1 | AP | FA seq. | FA / camera-day "
        "| Detected seq. | Median delay (min) | Frames | Seq. |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for subset, by_rule in report["test"].items():
        for rule, m in by_rule.items():
            lines.append(
                f"| {subset} | {rule} | {_fmt(m['precision'])} | {_fmt(m['recall'])} "
                f"| {_fmt(m['f1'])} | {_fmt(m['average_precision'])} "
                f"| {_fmt(m['false_alarm_rate'])} | {_fmt(m['false_alarms_per_camera_day'])} "
                f"| {_fmt(m['detection_rate'])} "
                f"| {_fmt(m['median_delay_min'])} | {m['n_frames']} | {m['n_sequences']} |"
            )
    lines += [
        "",
        "Frame metrics: online decision `persistence score >= threshold`, label = 1 when"
        " offset_s >= 0. Sequence metrics follow M3's protocol: `KOfNAlertRule` on the"
        " single-frame scores, run separately before ignition and from ignition on; FA seq. is"
        " the share of sequences with an alert before ignition, FA / camera-day divides those"
        " alerts by the camera time observed before ignition, and the delay is the offset of the"
        " first alert from ignition on.",
        "",
        "Notes and limits:",
        "",
        *[f"{i}. {note}" for i, note in enumerate(report["notes"], 1)],
        "",
        "Val grid (k, n, best threshold, val F1):",
        "",
        "| k | n | threshold | val F1 |",
        "|---|---|---|---|",
        *[
            f"| {g['k']} | {g['n']} | {g['threshold']:.4f} | {g['val_f1']:.3f} |"
            for g in report["val_grid"]
        ],
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from emberwatch.frame_detection.figlib_predictions import file_sha256, load_detections
    from emberwatch.frame_detection.persistence_baseline import (
        add_persistence,
        best_in_grid,
        evaluate,
        select_on_val,
        to_i4,
    )
    from emberwatch.temporal_detection.data.figlib import (
        camera_viewpoint,
        load_splits,
        unseen_viewpoints,
    )

    args = parse_args(argv)
    splits = load_splits(args.splits)
    args.out.mkdir(parents=True, exist_ok=True)

    # 1. val only: choose k, n and the threshold
    val = load_detections(args.detections / "figlib_detections_val.csv")
    val_meta = json.loads((args.detections / "figlib_detections_val.json").read_text("utf-8"))
    missing_val = _coverage(val, splits, "val")
    if missing_val and not args.allow_incomplete:
        print(f"val: {len(missing_val)} sequence(s) without detections", file=sys.stderr)
        return 1
    selection, grid = select_on_val(val, max_n=args.max_n, min_k=args.min_k)
    unconstrained = best_in_grid(grid)
    discarded = unconstrained != selection
    single = grid.query("k == 1 and n == 1").iloc[0]
    selection_path = args.out / "persistence_selection.json"
    selection_path.write_text(
        json.dumps(
            {
                **selection.as_dict(),
                "single_frame_threshold": float(single.threshold),
                "single_frame_val_f1": float(single.val_f1),
                "min_k": args.min_k,
                "unconstrained_selection": unconstrained.as_dict(),
                "unconstrained_discarded": discarded,
                "val_cache_sha256": file_sha256(args.detections / "figlib_detections_val.csv"),
                "val_sequences": int(val["sequence_id"].nunique()),
                "val_missing": missing_val,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"val: k={selection.k} n={selection.n} threshold={selection.threshold:.4f} "
        f"F1={selection.val_f1:.3f} -> {selection_path}"
    )

    # 2. test: evaluate the frozen choice, export I4
    test = load_detections(args.detections / "figlib_detections_test.csv")
    test_meta = json.loads((args.detections / "figlib_detections_test.json").read_text("utf-8"))
    if test_meta != val_meta:
        print("val and test detections were made with different settings", file=sys.stderr)
        return 1
    missing_test = _coverage(test, splits, "test")
    if missing_test and not args.allow_incomplete:
        print(f"test: {len(missing_test)} sequence(s) without detections", file=sys.stderr)
        return 1
    test = add_persistence(test, selection.k, selection.n)
    unseen = unseen_viewpoints(splits)
    subsets = {
        "all": test,
        "unseen cameras": test[test["camera_id"].map(camera_viewpoint).isin(unseen)],
    }
    results = {
        name: {
            "single frame": evaluate(frames, 1, 1, float(single.threshold)),
            f"{selection.k} of {selection.n}": evaluate(
                frames, selection.k, selection.n, selection.threshold
            ),
            **(
                {
                    f"{unconstrained.k} of {unconstrained.n} (k < {args.min_k}, discarded)": (
                        evaluate(frames, unconstrained.k, unconstrained.n, unconstrained.threshold)
                    )
                }
                if discarded
                else {}
            ),
        }
        for name, frames in subsets.items()
        if len(frames)
    }

    model_version = f"{MODEL_NAME}-k{selection.k}of{selection.n}@{MODEL_VERSION}"
    i4_path = args.out / "frame_predictions.csv"
    i4 = to_i4(test, model_version)
    i4.to_csv(i4_path, index=False, lineterminator="\n")
    report = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "incomplete": bool(missing_val or missing_test),
        "val_missing": missing_val,
        "test_missing": missing_test,
        "weights_sha256": val_meta["weights_sha256"],
        "detection_settings": val_meta,
        "selection": selection.as_dict(),
        "single_frame": {"threshold": float(single.threshold), "val_f1": float(single.val_f1)},
        "min_k": args.min_k,
        "unconstrained_selection": unconstrained.as_dict(),
        "unconstrained_discarded": discarded,
        "notes": _notes(selection, unconstrained, args.min_k),
        "val_grid": grid.to_dict(orient="records"),
        "test": results,
        "i4": {
            "path": i4_path.as_posix(),
            "rows": len(i4),
            "sha256": file_sha256(i4_path),
            "model_version": model_version,
        },
    }
    (args.out / "figlib_persistence_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (args.out / "figlib_persistence_report.md").write_text(_markdown(report), encoding="utf-8")
    print(_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
