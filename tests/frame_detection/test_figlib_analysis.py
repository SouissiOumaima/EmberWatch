import json

import numpy as np
import pandas as pd

from emberwatch.frame_detection.figlib_analysis import (
    by_box_size,
    by_camera,
    by_hour,
    delay_false_alarm_curve,
    false_positive_frames,
    pr_curve,
)
from emberwatch.frame_detection.persistence_baseline import average_precision


def frames_table():
    """Two sequences, one frame per minute, 20 before ignition and 10 after."""
    rows = []
    for s, cam in enumerate(["cam-a", "cam-b"]):
        for offset in range(-1200, 600, 60):
            boxes = []
            if offset >= 120:
                boxes.append([100, 100, 180, 160, 0.8])  # smoke, 80 x 60 px
            if cam == "cam-a" and offset in (-600, -540):
                boxes.append([500, 50, 520, 70, 0.4])  # small false positive, 20 x 20 px
            rows.append(
                {
                    "sequence_id": f"seq{s}",
                    "camera_id": cam,
                    "timestamp": (
                        pd.Timestamp("2020-07-01T15:00:00Z") + pd.Timedelta(seconds=offset)
                    ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "score": max((b[4] for b in boxes), default=0.0),
                    "boxes": json.dumps(boxes),
                }
            )
    return pd.DataFrame(rows)


def test_pr_curve_matches_brute_force_and_ap():
    rng = np.random.default_rng(0)
    labels = rng.integers(0, 2, 200)
    scores = np.round(rng.random(200) * labels * 0.5 + rng.random(200) * 0.5, 2)
    curve = pr_curve(labels, scores)
    for row in curve.sample(10, random_state=0).itertuples():
        d = scores >= row.threshold
        assert np.isclose(row.precision, (labels & d).sum() / d.sum())
        assert np.isclose(row.recall, (labels & d).sum() / labels.sum())
    # step-wise area under this curve is the AP of persistence_baseline
    recall = np.r_[0, curve["recall"].to_numpy()]
    ap = float(np.sum(np.diff(recall) * curve["precision"].to_numpy()))
    assert np.isclose(ap, average_precision(labels, scores))


def test_delay_curve_and_false_positive_tables():
    frames = frames_table()
    curve = delay_false_alarm_curve(frames, 1, 1, thresholds=np.array([0.3, 0.5]))
    low, high = curve.iloc[0], curve.iloc[1]
    assert low["false_alarms_per_camera_day"] > 0 and high["false_alarms_per_camera_day"] == 0
    assert low["detection_rate"] == high["detection_rate"] == 1.0
    assert high["median_delay_min"] == 2.0

    fp = false_positive_frames(frames, 0.3)
    assert len(fp) == 40 and int(fp["false_positive"].sum()) == 2
    assert set(fp["hour"]) == {7}  # 14:40-14:59 UTC is 07:40-07:59 in July (PDT)
    hours = by_hour(fp)
    assert hours["frames"].sum() == 40 and hours["fp_frames"].sum() == 2
    cams = by_camera(fp)
    assert cams.iloc[0]["camera_id"] == "cam-a" and cams.iloc[0]["rate"] == 2 / 20
    sizes = by_box_size(fp).set_index("size_px")
    assert sizes.loc["16-32", "boxes"] == 2 and sizes["boxes"].sum() == 2


def test_operating_points_are_chosen_on_val_and_measured_on_test():
    from emberwatch.frame_detection.figlib_analysis import operating_points, threshold_for_recall

    val = frames_table()
    test = frames_table().assign(sequence_id=lambda d: "t" + d["sequence_id"])
    # val positives: 20 frames, 16 with smoke at 0.8 (offset >= 120): max recall 0.8
    assert threshold_for_recall(val, 1, 1, 0.8) == 0.8
    assert threshold_for_recall(val, 1, 1, 0.9) is None
    rows = operating_points(val, test, 1, 1, recalls=(0.5, 0.9))
    assert rows[0]["reachable_on_val"] and rows[0]["val"]["threshold"] == 0.8
    assert rows[0]["test"]["recall"] == 0.8 and rows[0]["test"]["precision"] == 1.0
    assert rows[1] == {"target_recall": 0.9, "reachable_on_val": False}
