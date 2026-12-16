"""Work package 1.8: metrics on cameras never seen in training (no deep learning)."""

import json

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection import evaluate_unseen as eu
from emberwatch.temporal_detection.data.figlib import load_splits


def _splits() -> pd.DataFrame:
    rows = [
        # seen viewpoint: aa-n is in train and test
        ("20200101_FIRE_aa-n-mobo-c", "train"),
        ("20200301_FIRE_aa-n-mobo-c", "test"),
        # unseen viewpoint, seen site: aa-s only in test, aa-n in train
        ("20200401_FIRE_aa-s-mobo-c", "test"),
        # unseen site: no camera of tower bb outside test
        ("20200501_FIRE_bb-e-mobo-c", "test"),
        ("20200601_FIRE_cc-w-mobo-c", "val"),
    ]
    return pd.DataFrame(
        {
            "sequence_id": [r[0] for r in rows],
            "fire_id": [r[0].rsplit("_", 1)[0] for r in rows],
            "camera_id": [r[0].rsplit("_", 1)[1] for r in rows],
            "split": [r[1] for r in rows],
        }
    )


def test_groups_of_the_test_sequences():
    groups = eu.sequence_groups(_splits()).set_index("sequence_id")
    assert len(groups) == 3
    assert not groups.loc["20200301_FIRE_aa-n-mobo-c", "unseen_viewpoint"]
    assert groups.loc["20200401_FIRE_aa-s-mobo-c", "unseen_viewpoint"]
    assert not groups.loc["20200401_FIRE_aa-s-mobo-c", "unseen_site"]
    assert groups.loc["20200501_FIRE_bb-e-mobo-c", "unseen_site"]
    assert eu.members(groups.reset_index(), "unseen site") == {"20200501_FIRE_bb-e-mobo-c"}


def test_site_aliases_count_as_the_same_tower():
    # sp is the old code of stgo (Santiago Peak): a new stgo direction is not a new site
    splits = pd.DataFrame(
        {
            "sequence_id": ["20180101_FIRE_sp-n-mobo-c", "20240101_FIRE_stgo-e-mobo-c"],
            "fire_id": ["20180101_FIRE", "20240101_FIRE"],
            "camera_id": ["sp-n-mobo-c", "stgo-e-mobo-c"],
            "split": ["train", "test"],
        }
    )
    groups = eu.sequence_groups(splits)
    assert groups["unseen_viewpoint"].item() and not groups["unseen_site"].item()


def _frames(sequence_ids, detected: set[str], false_alarm: set[str]) -> pd.DataFrame:
    rows = []
    for sid in sequence_ids:
        for i in range(10):
            offset = (i - 5) * 60
            before = offset < 0
            high = (sid in false_alarm and before and i in (1, 2)) or (
                sid in detected and not before and i >= 6
            )
            rows.append({"sequence_id": sid, "camera_id": sid,
                         "timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                         + pd.Timedelta(minutes=i), "offset_s": offset,
                         "label": int(not before), "score": 0.9 if high else 0.1})  # fmt: skip
    return pd.DataFrame(rows)


def test_compare_reports_each_group():
    splits = _splits()
    groups = eu.sequence_groups(splits)
    frames = _frames(
        groups["sequence_id"],
        detected={"20200401_FIRE_aa-s-mobo-c", "20200501_FIRE_bb-e-mobo-c"},
        false_alarm={"20200301_FIRE_aa-n-mobo-c"},
    )
    result = eu.compare(frames, groups, eu._k_of_n(0.5), draws=50)
    seen, unseen = result["groups"]["seen"], result["groups"]["unseen viewpoint"]
    assert seen["recall"] == 0.0 and seen["false_alarms"] == 1
    assert unseen["recall"] == 1.0 and unseen["false_alarms"] == 0
    # too few viewpoints for an interval
    assert result["difference_95ci"]["unseen viewpoint - seen"].startswith("not computed")


def test_cluster_bootstrap_resamples_whole_viewpoints():
    # two viewpoints, one always detected, one never: a sequence bootstrap would give many
    # intermediate values, a viewpoint bootstrap only 0, 0.5 or 1
    a = pd.DataFrame({"sequence_id": [f"a{i}" for i in range(10)], "detected": [True] * 10,
                      "false_alarms": 0, "time_to_detection_min": 1.0})  # fmt: skip
    b = pd.DataFrame({"sequence_id": [f"b{i}" for i in range(10)],
                      "detected": [True] * 5 + [False] * 5, "false_alarms": 0,
                      "time_to_detection_min": [1.0] * 5 + [np.nan] * 5})  # fmt: skip
    viewpoint_of = pd.Series(
        {**{f"a{i}": "x" for i in range(10)},
         **{f"b{i}": ("y" if i < 5 else "z") for i in range(10)}}
    )  # fmt: skip
    days = pd.Series(1.0, index=viewpoint_of.index)
    ci = eu._bootstrap_difference(a, b, days, viewpoint_of, draws=400, seed=0)
    assert ci["recall"] == [-1.0, 0.0]


def test_end_to_end_on_the_real_split(tmp_path):
    splits = load_splits(eu.SPLITS_CSV)
    groups = eu.sequence_groups(splits)
    assert groups["unseen_viewpoint"].sum() == 32  # as in docs/figlib_splits_report.md
    rng = np.random.default_rng(0)
    frames = _frames(groups["sequence_id"], detected=set(groups["sequence_id"]), false_alarm=set())
    frames["score"] = np.clip(frames["score"] + rng.normal(0, 0.05, len(frames)), 0, 1)
    path = tmp_path / "test.csv"
    frames.to_csv(path, index=False)
    out = tmp_path / "out"
    assert eu.main(["--model", "m", str(path), "--threshold", "m", "0.5", "--out", str(out)]) == 0
    report = json.loads((out / "unseen_cameras.json").read_text())
    assert report["composition"]["unseen viewpoint"]["sequences"] == 32
    groups_metrics = report["models"]["m"]["2 of 3, raw 0.5"]["groups"]
    assert groups_metrics["seen"]["recall"] == pytest.approx(1.0)
    assert list((out).glob("unseen_viewpoints_m_*.csv"))
