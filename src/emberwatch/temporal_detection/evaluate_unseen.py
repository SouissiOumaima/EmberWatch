"""Work package 1.8: does the detector hold on cameras never seen in training?

The I1 split holds whole camera viewpoints out of train and val (`make_splits`): 32 of the
74 test sequences come from 13 viewpoints never seen in training. This module splits the
test predictions into three groups and compares them with the same rules:

- `seen`: viewpoint also present in train or val;
- `unseen viewpoint`: viewpoint never in train/val (another direction of the same tower
  may be);
- `unseen site`: stricter subset, no camera of that tower in train/val at all.

For each group and each rule: frame AUC, share of fires detected, false alarms per
camera-day, mean time to detection, sequence F1; and a 95 % bootstrap interval of the
unseen-minus-seen difference. The bootstrap resamples whole viewpoints within each group
(sequences of one camera are not independent: `rm-e` alone gives 11 of the 32 unseen
sequences), and is skipped for a group with fewer than `MIN_VIEWPOINTS` viewpoints. A per-viewpoint
table lists every unseen camera. The composition of the groups (recording year, original
frame size when known) is reported too, since it can confound the comparison.

Rules: the tuned 2-of-3 threshold of each model (`--threshold NAME VALUE`) and, with
`--rules alert_rules.json` (WP 1.7), the calibrated operating points chosen on val.

Example:
    python -m emberwatch.temporal_detection.evaluate_unseen \\
        --model baseline results/baseline_test.csv --threshold baseline 0.70 \\
        --model m3_t5 results/m3_t5_test.csv --threshold m3_t5 0.95 \\
        --rules reports/temporal_detection/alert_rule/alert_rules.json \\
        --out reports/temporal_detection/unseen
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.common.persistence import KOfNAlertRule
from emberwatch.temporal_detection.alert_rule import AlertRuleConfig
from emberwatch.temporal_detection.data.figlib import (
    camera_viewpoint,
    load_splits,
    sequence_date,
    unseen_viewpoints,
)
from emberwatch.temporal_detection.evaluate import (
    frame_metrics,
    metrics_from_table,
    negative_camera_days,
    sequence_table,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SPLITS_CSV = REPO_ROOT / "contracts/figlib_splits.csv"
FRAME_SIZES_CSV = REPO_ROOT / "configs/temporal_detection/figlib_frame_sizes.csv"
GROUPS = ("seen", "unseen viewpoint", "unseen site")
BOOTSTRAP = 2000
MIN_VIEWPOINTS = 8  # below this, a bootstrap interval of the group would be meaningless


def site(viewpoint: str) -> str:
    """Tower of a viewpoint: "stgo-n" -> "stgo"."""
    return viewpoint.split("-")[0]


def sequence_groups(splits: pd.DataFrame) -> pd.DataFrame:
    """Test sequences with their viewpoint, site and group flags."""
    viewpoints = splits["camera_id"].map(camera_viewpoint)
    seen_sites = {site(v) for v in viewpoints[splits["split"] != "test"]}
    unseen = unseen_viewpoints(splits)
    test = splits[splits["split"] == "test"].assign(viewpoint=viewpoints)
    test = test.assign(
        site=test["viewpoint"].map(site),
        unseen_viewpoint=test["viewpoint"].isin(unseen),
    )
    test["unseen_site"] = ~test["site"].isin(seen_sites)
    test["year"] = test["sequence_id"].map(lambda s: int(sequence_date(s)[:4]))
    return test.reset_index(drop=True)


def members(groups: pd.DataFrame, group: str) -> set[str]:
    if group == "seen":
        mask = ~groups["unseen_viewpoint"]
    elif group == "unseen viewpoint":
        mask = groups["unseen_viewpoint"]
    elif group == "unseen site":
        mask = groups["unseen_site"]
    else:
        raise ValueError(group)
    return set(groups.loc[mask, "sequence_id"])


RuleFactory = Callable[[], object]


def _metrics(frames: pd.DataFrame, table: pd.DataFrame) -> dict[str, float]:
    m = metrics_from_table(table, negative_camera_days(frames))
    m["frame_auc"] = frame_metrics(frames["label"], frames["score"])["auc"]
    return m


def _bootstrap_difference(
    a: pd.DataFrame,
    b: pd.DataFrame,
    days: pd.Series,
    viewpoint_of: pd.Series,
    draws: int,
    seed: int,
) -> dict[str, list[float]]:
    """95 % interval of (b - a) for recall, false alarms per day and mean delay.

    Whole viewpoints are resampled with replacement within each table (cluster bootstrap).
    """
    rng = np.random.default_rng(seed)

    def arrays(table):
        t = table.set_index("sequence_id")
        clusters = viewpoint_of.reindex(t.index).to_numpy()
        index_of = {v: np.flatnonzero(clusters == v) for v in pd.unique(clusters)}
        return (
            t["detected"].to_numpy(dtype=float),
            t["false_alarms"].to_numpy(dtype=float),
            t["time_to_detection_min"].to_numpy(dtype=float),
            days.reindex(t.index).fillna(0).to_numpy(),
            list(index_of.values()),
        )

    xa, xb = arrays(a), arrays(b)
    out = {"recall": [], "false_alarms_per_camera_day": [], "mean_time_to_detection_min": []}
    for _ in range(draws):
        stats = []
        for det, fa, delay, exposure, clusters in (xa, xb):
            chosen = rng.integers(0, len(clusters), len(clusters))
            pick = np.concatenate([clusters[c] for c in chosen])
            stats.append(
                (
                    det[pick].mean(),
                    fa[pick].sum() / max(exposure[pick].sum(), 1e-9),
                    np.nanmean(delay[pick]) if np.isfinite(delay[pick]).any() else np.nan,
                )
            )
        for key, va, vb in zip(out, stats[0], stats[1], strict=True):
            out[key].append(vb - va)
    return {
        key: [round(float(np.nanpercentile(v, 2.5)), 3), round(float(np.nanpercentile(v, 97.5)), 3)]
        for key, v in out.items()
    }


def compare(
    frames: pd.DataFrame,
    groups: pd.DataFrame,
    rule: RuleFactory,
    draws: int = BOOTSTRAP,
    seed: int = 0,
) -> dict:
    """Metrics per group for one rule, and the unseen-minus-seen bootstrap intervals."""
    table = sequence_table(frames, rule=rule)
    days = pd.Series({sid: negative_camera_days(seq) for sid, seq in frames.groupby("sequence_id")})
    result: dict = {"groups": {}, "difference_95ci": {}}
    tables = {}
    for group in GROUPS:
        ids = members(groups, group)
        part = frames[frames["sequence_id"].isin(ids)]
        tables[group] = table[table["sequence_id"].isin(ids)]
        metrics = _metrics(part, tables[group]) if len(part) else {}
        result["groups"][group] = {
            k: round(float(v), 4) for k, v in metrics.items() if isinstance(v, int | float)
        }
    viewpoint_of = groups.set_index("sequence_id")["viewpoint"]
    for group in GROUPS[1:]:
        n_viewpoints = viewpoint_of.reindex(tables[group]["sequence_id"]).nunique()
        key = f"{group} - seen"
        if n_viewpoints >= MIN_VIEWPOINTS:
            result["difference_95ci"][key] = _bootstrap_difference(
                tables["seen"], tables[group], days, viewpoint_of, draws, seed
            )
        else:
            result["difference_95ci"][key] = f"not computed: {n_viewpoints} viewpoints only"
    return result


def per_viewpoint(frames: pd.DataFrame, groups: pd.DataFrame, rule: RuleFactory) -> pd.DataFrame:
    """One row per unseen viewpoint: sequences, detected, false alarms, delays."""
    table = sequence_table(frames, rule=rule).merge(
        groups[["sequence_id", "viewpoint", "site", "unseen_viewpoint", "unseen_site"]]
    )
    unseen = table[table["unseen_viewpoint"]]
    rows = []
    for viewpoint, part in unseen.groupby("viewpoint"):
        delays = part["time_to_detection_min"].dropna()
        rows.append(
            {
                "viewpoint": viewpoint,
                "unseen_site": bool(part["unseen_site"].iloc[0]),
                "sequences": len(part),
                "detected": int(part["detected"].sum()),
                "false_alarms": int(part["false_alarms"].sum()),
                "mean_time_to_detection_min": round(float(delays.mean()), 1)
                if len(delays)
                else None,
            }
        )
    return pd.DataFrame(rows)


def composition(groups: pd.DataFrame, frame_sizes: dict[str, tuple[int, int]]) -> dict:
    """Recording years and original frame sizes per group (possible confounders)."""
    out = {}
    for group in GROUPS:
        part = groups[groups["sequence_id"].isin(members(groups, group))]
        entry = {
            "sequences": len(part),
            "viewpoints": int(part["viewpoint"].nunique()),
            "median_year": float(part["year"].median()) if len(part) else None,
            "share_before_2021": round(float((part["year"] < 2021).mean()), 3)
            if len(part)
            else None,
        }
        sizes = [frame_sizes[s] for s in part["sequence_id"] if s in frame_sizes]
        if sizes:
            entry["share_4_3_frames"] = round(sum(w * 3 == h * 4 for w, h in sizes) / len(sizes), 3)
        out[group] = entry
    return out


def _k_of_n(threshold: float) -> RuleFactory:
    return lambda: KOfNAlertRule(2, 3, threshold)


def rules_for(name: str, thresholds: dict[str, float], rules_json: dict | None) -> dict:
    rules: dict[str, RuleFactory] = {}
    if name in thresholds:
        rules[f"2 of 3, raw {thresholds[name]:g}"] = _k_of_n(thresholds[name])
    if rules_json and name in rules_json:
        for label, point in rules_json[name]["operating_points"].items():
            rules[f"WP 1.7 {label}"] = AlertRuleConfig(**point["rule"]).build
    return rules


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", nargs=2, action="append", required=True,
                        metavar=("NAME", "TEST_CSV"))  # fmt: skip
    parser.add_argument("--threshold", nargs=2, action="append", default=[],
                        metavar=("NAME", "VALUE"),
                        help="Tuned 2-of-3 threshold of a model.")  # fmt: skip
    parser.add_argument("--rules", type=Path, help="alert_rules.json of WP 1.7.")
    parser.add_argument("--splits", type=Path, default=SPLITS_CSV)
    parser.add_argument("--frame-sizes", type=Path, default=FRAME_SIZES_CSV)
    parser.add_argument("--out", type=Path, default=Path("reports/temporal_detection/unseen"))
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    groups = sequence_groups(load_splits(args.splits))
    thresholds = {name: float(value) for name, value in args.threshold}
    rules_json = json.loads(args.rules.read_text(encoding="utf-8")) if args.rules else None
    frame_sizes = {}
    if args.frame_sizes.is_file():
        sizes = pd.read_csv(args.frame_sizes)
        frame_sizes = {r.sequence_id: (r.width, r.height) for r in sizes.itertuples()}

    report: dict = {"composition": composition(groups, frame_sizes), "models": {}}
    print("Test composition:")
    for group, entry in report["composition"].items():
        print(f"  {group:>16}: {entry}")
    for name, path in args.model:
        frames = pd.read_csv(path)
        frames = frames[frames["sequence_id"].isin(groups["sequence_id"])]
        report["models"][name] = {}
        for label, rule in rules_for(name, thresholds, rules_json).items():
            result = compare(frames, groups, rule)
            report["models"][name][label] = result
            table = per_viewpoint(frames, groups, rule)
            slug = label.replace(" ", "_").replace(",", "").replace(".", "")
            table.to_csv(args.out / f"unseen_viewpoints_{name}_{slug}.csv", index=False)
            print(f"{name} | {label}")
            for group, m in result["groups"].items():
                if m:
                    print(
                        f"  {group:>16}: AUC {m['frame_auc']:.3f}, detected {m['recall']:.3f}, "
                        f"{m['false_alarms_per_camera_day']:.1f} FA/day, "
                        f"{m['mean_time_to_detection_min']:.1f} min, F1 {m['f1']:.3f}"
                    )
            for key, ci in result["difference_95ci"].items():
                if isinstance(ci, str):
                    print(f"  {key}: {ci}")
                else:
                    print(
                        f"  {key}: detected {ci['recall']}, "
                        f"FA/day {ci['false_alarms_per_camera_day']}, "
                        f"delay {ci['mean_time_to_detection_min']}"
                    )
    path = args.out / "unseen_cameras.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
