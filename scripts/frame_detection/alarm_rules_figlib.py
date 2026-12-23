"""Alarm rules after YOLO on FIgLib, without retraining (protocol: docs/m2_regles_alarme.md).

    python scripts/frame_detection/alarm_rules_figlib.py val    # grid and choice, val only
    python scripts/frame_detection/alarm_rules_figlib.py test   # once: baseline + frozen rule

`val` writes the grid and the chosen rule to data/processed/frame_detection/ and the frozen rule
to configs/frame_detection/alarm_rules.yaml (to commit before the test). `test` reads that file,
refuses to run a second time (the result file exists), and writes the result with bootstrap
intervals by sequence. Neither touches the official I4 file nor the demo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml

from emberwatch.frame_detection import alarm_rules as ar

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "interim" / "frame_detection" / "figlib_detections_{split}.csv"
OUT = ROOT / "data" / "processed" / "frame_detection"
CONFIG = ROOT / "configs" / "frame_detection" / "alarm_rules.yaml"
TEST_RESULT = OUT / "alarm_rules_test.json"

BASELINE = ar.AlarmRule(0.1534, 0.1534, 2, 5)
GRID = {
    "tau_ons": [0.1534, 0.20, 0.25, 0.30],
    "tau_offs": [0.10, 0.05],
    "pairs": [(2, 5), (3, 5), (2, 3)],
    "spatials": [False, True],
    "presences": [None, 0.3, 0.6],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(split: str) -> tuple[list[dict], Path]:
    path = Path(str(CACHE).format(split=split))
    return ar.prepare(pd.read_csv(path)), path


def run(sequences: list[dict], rule: ar.AlarmRule, suppressed: dict) -> pd.DataFrame:
    return ar.sequence_records(sequences, rule, suppressed.get(rule.fixed_presence))


def precompute(sequences: list[dict], presences) -> dict:
    return {
        p: {s["sequence_id"]: ar.suppress_fixed(s["times_s"], s["boxes"], p) for s in sequences}
        for p in presences
        if p is not None
    }


def val() -> int:
    sequences, path = load("val")
    rules = ar.grid(**GRID)
    suppressed = precompute(sequences, GRID["presences"])
    rows = []
    for i, rule in enumerate(rules, 1):
        rows.append(
            {
                **rule.as_dict(),
                "components": rule.components,
                **ar.summarize(run(sequences, rule, suppressed)),
            }
        )
        if i % 24 == 0:
            print(f"{i}/{len(rules)} rules", flush=True)
    table = pd.DataFrame(rows)
    baseline = ar.summarize(run(sequences, BASELINE, suppressed))
    chosen = ar.choose(table, baseline)
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "alarm_rules_val_grid.csv", index=False)
    if chosen is None:
        rule, val_metrics = BASELINE, baseline
        print("No rule beats the baseline on val: the baseline is kept.")
    else:
        presence = None if pd.isna(chosen.fixed_presence) else float(chosen.fixed_presence)
        rule = ar.AlarmRule(
            float(chosen.tau_on),
            float(chosen.tau_off),
            int(chosen.k),
            int(chosen.n),
            bool(chosen.spatial),
            presence,
        )
        val_metrics = ar.summarize(run(sequences, rule, suppressed))
    frozen = {
        "frozen_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol": "docs/m2_regles_alarme.md",
        "rule": rule.as_dict(),
        "baseline": BASELINE.as_dict(),
        "val": {"rule": val_metrics, "baseline": baseline},
        "val_cache_sha256": sha256(path),
        "grid_size": len(rules),
    }
    CONFIG.write_text(
        "# Alarm rule after YOLO frozen on FIgLib val (docs/m2_regles_alarme.md). Do not edit:\n"
        "# the test was run once with this rule.\n" + yaml.safe_dump(frozen, sort_keys=False),
        encoding="utf-8",
    )
    (OUT / "alarm_rules_val_choice.json").write_text(json.dumps(frozen, indent=2), encoding="utf-8")
    cols = [
        "tau_on",
        "tau_off",
        "k",
        "n",
        "spatial",
        "fixed_presence",
        "false_alarms_per_camera_day",
        "recall",
        "precision",
        "detected",
        "median_delay_min",
    ]
    kept = table[
        (table["recall"] >= baseline["recall"]) & (table["detected"] >= baseline["detected"])
    ]
    print("baseline val:", json.dumps({k: baseline[k] for k in cols[6:]}))
    print(f"{len(kept)} of {len(table)} rules keep recall and detections; best 10 by false alarms:")
    print(kept.sort_values("false_alarms_per_camera_day")[cols].head(10).to_string(index=False))
    print("frozen:", rule)
    return 0


def test() -> int:
    if TEST_RESULT.exists():
        print(f"{TEST_RESULT} exists: the test has already been run once. Nothing is done.")
        return 1
    frozen = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    rule = ar.AlarmRule(**frozen["rule"])
    sequences, path = load("test")
    suppressed = precompute(sequences, [rule.fixed_presence])
    before = run(sequences, BASELINE, suppressed)
    after = run(sequences, rule, suppressed)
    b, a = ar.summarize(before), ar.summarize(after)
    result = {
        "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol": "docs/m2_regles_alarme.md",
        "rule": rule.as_dict(),
        "baseline": BASELINE.as_dict(),
        "test_cache_sha256": sha256(path),
        "test": {"baseline": b, "rule": a},
        "relative_change_false_alarms": a["false_alarms_per_camera_day"]
        / b["false_alarms_per_camera_day"]
        - 1,
        "target_false_alarms_per_camera_day": round(0.7 * b["false_alarms_per_camera_day"], 3),
        "bootstrap_95": ar.bootstrap(before, after, n_boot=2000, seed=0),
        "per_sequence": {"baseline": before.to_dict("records"), "rule": after.to_dict("records")},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    TEST_RESULT.write_text(json.dumps(result, indent=2, default=float), encoding="utf-8")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "per_sequence"}, indent=2, default=float
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["val", "test"])
    args = parser.parse_args(argv)
    return val() if args.step == "val" else test()


if __name__ == "__main__":
    sys.exit(main())
