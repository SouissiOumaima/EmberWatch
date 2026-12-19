"""Robustness test of the replay worker (work package 1.8, specification section 10).

The specification asks for no crash on missing frames, camera rotation or night frames, and a
degraded mode that is clearly signalled. This replays the same test cameras as the worker,
without the API, once per scenario, with faults injected into the frames:

- `clean`: the frames as they are (reference; no degraded mode expected);
- `missing`: 10 % of the frames unreadable, 5 % uniform grey (blank sensor), and 15 minutes
  without any frame, from 25 to 10 min before ignition;
- `night`: every frame up to 15 min before ignition darkened as at night (7 % of the light
  plus sensor noise), daylight afterwards;
- `rotation`: from 10 min before ignition, the camera turned: the view slides 100 pixels
  sideways (about 5 % of the width);
- `overload`: no fault, but replayed at `--overload-speed` (5 = five times the load of the
  cameras); older frames are skipped when the worker is `--max-lag` seconds late.

For each scenario: crash or not, the frame statuses against the faults injected, the degraded
periods, detections, false alarms, time to detection and decision delays.

`--calibrate` first checks the thresholds of the frame checks on clean frames (all sequences
of `--calibrate-split` on disk): brightness, contrast and view shift between consecutive
frames, and the frames that would be flagged. Every flag there is a false alarm of the checks.

Example (same paths as the worker):
    python -m backend.app.workers.robustness_test \\
        --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt \\
        --alert-rule alert_rules.json --onnx onnx --cameras 10 --calibrate \\
        --out robustness_test.json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from backend.app.workers.inference_worker import (
    build_parser,
    frame_guard,
    load_cameras,
    prepare,
    replay_schedule,
    run,
)
from emberwatch.temporal_detection.data.figlib import load_frame
from emberwatch.temporal_detection.data.sequences import frame_table
from emberwatch.temporal_detection.frame_checks import FrameGuard, small_grey, view_shift
from emberwatch.temporal_detection.frame_sizes import load_frame_sizes

SCENARIOS = ("clean", "missing", "night", "rotation", "overload")
PAN_PX = 100


class _Collect:
    """Publisher without API: keeps the alerts in memory."""

    def __init__(self) -> None:
        self.alerts = []

    def publish(self, alert) -> str:
        self.alerts.append(alert)
        return "created"


def night(image: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Night-like frame: 7 % of the light and some sensor noise."""
    dark = image.astype(np.float32) * 0.07 + rng.normal(0, 2, image.shape)
    return np.clip(dark, 0, 255).astype(np.uint8)


def pan(image: np.ndarray, pixels: int = PAN_PX) -> np.ndarray:
    """The camera turned: the view slides left, the new edge repeats the last column."""
    return np.concatenate([image[:, pixels:], np.repeat(image[:, -1:], pixels, axis=1)], axis=1)


def faults(scenario: str, frames: pd.DataFrame, seed: int = 0) -> tuple[pd.DataFrame, dict]:
    """Frames to replay and the fault of each path ("unreadable", "blank", "night", "pan")."""
    rng = np.random.default_rng(seed)
    plan: dict[str, str] = {}
    if scenario == "missing":
        gap = (frames["offset_s"] >= -25 * 60) & (frames["offset_s"] < -10 * 60)
        frames = frames[~gap]
        draw = rng.random(len(frames))
        for path, u in zip(frames["path"], draw, strict=True):
            if u < 0.10:
                plan[str(path)] = "unreadable"
            elif u < 0.15:
                plan[str(path)] = "blank"
    elif scenario == "night":
        plan = {str(p): "night" for p in frames.loc[frames["offset_s"] < -15 * 60, "path"]}
    elif scenario == "rotation":
        plan = {str(p): "pan" for p in frames.loc[frames["offset_s"] >= -10 * 60, "path"]}
    return frames, plan


def faulty_loader(plan: dict[str, str], seed: int = 0):
    rng = np.random.default_rng(seed)

    def loader(path):
        fault = plan.get(str(path))
        if fault == "unreadable":
            raise OSError(f"cannot read {Path(path).name} (injected)")
        image = load_frame(path)
        if fault == "blank":
            return np.full_like(image, 128)
        if fault == "night":
            return night(image, rng)
        if fault == "pan":
            return pan(image)
        return image

    return loader


def expected_statuses(plan: dict[str, str], frames: pd.DataFrame, scenario: str) -> dict:
    """Statuses the checks should give: one per injected frame, one reset per camera."""
    counts = pd.Series(list(plan.values()), dtype=object).value_counts().to_dict()
    expected = {
        "missing": counts.get("unreadable", 0),
        "flat": counts.get("blank", 0),
        "dark": counts.get("night", 0),
    }
    by_sequence = frames.groupby("sequence_id")["offset_s"]
    if scenario == "rotation":  # sequences with frames before and after the turn
        expected["moved"] = int(((by_sequence.min() < -600) & (by_sequence.max() >= -600)).sum())
    if scenario == "missing":  # the 15-minute hole, in sequences with frames on both sides
        expected["gap"] = int(((by_sequence.min() < -1500) & (by_sequence.max() >= -600)).sum())
    return {k: v for k, v in expected.items() if v}


def summarize(report: dict, expected: dict, scenario: str) -> dict:
    sequences = report["sequences"].values()
    first = []
    false_alarms = detected = 0
    for entry in sequences:
        offsets = [a["offset_s"] for a in entry["alerts"]]
        false_alarms += sum(o < 0 for o in offsets)
        hits = [o for o in offsets if o >= 0]
        if hits:
            detected += 1
            first.append(hits[0] / 60)
    statuses = report["statuses"]
    signalled = {k: statuses.get(k, 0) for k in expected}
    unexpected = {
        k: v for k, v in statuses.items() if k not in expected and k not in ("ok", "late")
    }
    still_degraded = [
        e["camera_id"]
        for e in sequences
        if e["degraded"] and e["degraded"][-1]["to_offset_s"] is None
    ]
    return {
        "scenario": scenario,
        "crashed": False,
        "cameras": report["cameras"],
        "frames_received": report["frames_received"],
        "frames_scored": report["frames"],
        "statuses": statuses,
        "expected": expected,
        "signalled": signalled,
        "all_faults_signalled": all(signalled[k] >= v for k, v in expected.items()),
        "unexpected_statuses": unexpected,
        "degraded_periods": report["degraded_periods"],
        "still_degraded_at_end": still_degraded,
        "detected": detected,
        "false_alarms": false_alarms,
        "mean_time_to_detection_min": round(float(np.mean(first)), 2) if first else None,
        "decision_delay_ms": report["decision_delay_ms"],
        "decisions_over_10s": report["decisions_over_10s"],
        "seconds": report["seconds"],
    }


def calibrate(frames_root, splits: Path, split: str, guard: FrameGuard) -> dict:
    """Brightness, contrast and view shift of clean frames, and the frames flagged."""
    frames = frame_table(frames_root, splits=splits)
    frames = frames[frames["split"] == split] if "split" in frames else frames
    if frames.empty:
        return {"split": split, "frames": 0}
    cfg = guard.config
    means, stds, shifts, gaps = [], [], [], []
    flagged: dict[str, list[str]] = {}
    start = time.monotonic()
    for sequence_id, group in replay_schedule(frames).groupby("sequence_id", sort=False):
        check = FrameGuard(cfg)
        previous = None
        for frame in group.itertuples(index=False):
            try:
                image = load_frame(frame.path)
            except Exception:  # noqa: BLE001
                image = None
            result = check.check(sequence_id, image, frame.timestamp.to_pydatetime())
            if result.status != "ok":
                flagged.setdefault(result.status, []).append(Path(frame.path).name)
            if image is None:
                continue
            grey = small_grey(image, cfg.step)
            means.append(float(grey.mean()))
            stds.append(float(grey.std()))
            if previous is not None:
                dy, dx = view_shift(previous[0], grey)
                shifts.append(float(np.hypot(dy, dx)) * cfg.step)
                gaps.append((frame.timestamp - previous[1]).total_seconds())
            previous = (grey, frame.timestamp)

    def pct(values):
        if not values:
            return None
        return {
            q: round(float(np.percentile(values, q)), 1) for q in (0, 0.1, 1, 50, 99, 99.9, 100)
        }

    return {
        "split": split,
        "sequences": int(frames["sequence_id"].nunique()),
        "frames": len(means),
        "seconds": round(time.monotonic() - start, 1),
        "thresholds": {
            "dark_mean": cfg.dark_mean,
            "flat_std": cfg.flat_std,
            "max_gap_s": cfg.max_gap_s,
            "max_shift_px": cfg.max_shift_px,
        },
        "brightness_percentiles": pct(means),
        "contrast_percentiles": pct(stds),
        "shift_px_percentiles": pct(shifts),
        "gap_s_percentiles": pct(gaps),
        "flagged": {k: len(v) for k, v in flagged.items()},
        "flagged_examples": {k: v[:10] for k, v in flagged.items()},
    }


def markdown(results: list[dict]) -> str:
    rows = [
        "| Scenario | Crash | Faults injected | Signalled | Degraded periods | Still degraded "
        "at the end | Detected | False alarms | Mean time to detection | Decision delay max |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r.get("crashed"):
            rows.append(f"| {r['scenario']} | **yes**: {r['error']} |" + " |" * 8)
            continue
        expected = ", ".join(f"{k} {v}" for k, v in r["expected"].items()) or "none"
        signalled = ", ".join(f"{k} {v}" for k, v in r["signalled"].items()) or "-"
        extra = r["unexpected_statuses"]
        if extra:
            signalled += f" (+ {', '.join(f'{k} {v}' for k, v in extra.items())})"
        if r["statuses"].get("late"):
            signalled += f" (late {r['statuses']['late']})"
        ttd = r["mean_time_to_detection_min"]
        rows.append(
            f"| {r['scenario']} | no | {expected} | {signalled} | {r['degraded_periods']} | "
            f"{len(r['still_degraded_at_end'])} | {r['detected']}/{r['cameras']} | "
            f"{r['false_alarms']} | {'-' if ttd is None else f'{ttd:.1f} min'} | "
            f"{r['decision_delay_ms']['max'] / 1000:.1f} s |"
        )
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.description = __doc__
    parser.add_argument("--scenarios", nargs="+", default=list(SCENARIOS), choices=SCENARIOS)
    parser.add_argument("--overload-speed", type=float, default=5.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--calibrate", action="store_true", help="Check the thresholds first.")
    parser.add_argument("--calibrate-split", default="val")
    parser.add_argument("--out", type=Path, default=Path("robustness_test.json"))
    args = parser.parse_args(argv)
    if args.no_frame_checks:
        parser.error("the robustness test needs the frame checks")
    guard_template = frame_guard(args)
    results: dict = {"calibration": None, "scenarios": []}
    if args.calibrate:
        print(f"Calibration on the clean frames of {args.calibrate_split}...", flush=True)
        results["calibration"] = calibrate(
            args.frames_root, args.splits, args.calibrate_split, guard_template
        )
        print(json.dumps(results["calibration"], indent=1), flush=True)
    detector, frames, rule_text = prepare(args)
    if detector is None:
        print("No frame to replay: check --frames-root and --sequences.", file=sys.stderr)
        return 1
    cameras = load_cameras(args.cameras_json)
    sizes = load_frame_sizes(args.frame_sizes)
    for scenario in args.scenarios:
        played, plan = faults(scenario, frames, args.seed)
        expected = expected_statuses(plan, played, scenario)
        print(
            f"\n=== {scenario}: {played['sequence_id'].nunique()} cameras, {len(played)} frames, "
            f"{rule_text}, faults {expected or 'none'}",
            flush=True,
        )
        for camera_id in played["camera_id"].unique():
            detector.reset(camera_id)
        guard = FrameGuard(guard_template.config)
        speed = args.overload_speed if scenario == "overload" else 0
        try:
            report = run(
                detector,
                played,
                _Collect(),
                cameras,
                speed,
                loader=faulty_loader(plan, args.seed),
                frames_root=args.frames_root,
                frame_sizes=sizes,
                guard=guard,
                max_lag_s=(args.max_lag or None) if scenario == "overload" else None,
            )
            summary = summarize(report, expected, scenario)
        except Exception as error:  # noqa: BLE001 - a crash is a result of the test
            summary = {
                "scenario": scenario,
                "crashed": True,
                "error": f"{type(error).__name__}: {error}",
            }
        results["scenarios"].append(summary)
        args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    table = markdown(results["scenarios"])
    print("\n" + table)
    print(f"\nReport written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
