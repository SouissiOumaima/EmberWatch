"""Tests for frame and sequence metrics (no deep-learning dependency)."""

import math

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection.evaluate import (
    false_alarms_per_camera_day,
    frame_metrics,
    sequence_metrics,
    sequence_table,
    time_to_detection,
)


def _sequence(sequence_id: str, scores: list[float], first_offset: int = -180) -> pd.DataFrame:
    """Frames one minute apart, starting `first_offset` seconds before the first smoke."""
    offsets = [first_offset + 60 * i for i in range(len(scores))]
    return pd.DataFrame(
        {
            "sequence_id": sequence_id,
            "camera_id": "rm-n-mobo-c",
            "timestamp": pd.to_datetime(1_600_000_000 + np.array(offsets), unit="s", utc=True),
            "offset_s": offsets,
            "label": [int(o >= 0) for o in offsets],
            "score": scores,
        }
    )


def test_frame_metrics_perfect_and_random():
    perfect = frame_metrics([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9])
    assert perfect == {"accuracy": 1.0, "precision": 1.0, "recall": 1.0, "f1": 1.0, "auc": 1.0}
    assert frame_metrics([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5])["auc"] == 0.5
    assert math.isnan(frame_metrics([1, 1], [0.2, 0.9])["auc"])


def test_sequence_table_detection_delay_and_false_alarms():
    # offsets -180 -120 -60 | 0 60 120 180: no false alarm, 2 of 3 reached at offset 60
    detected = _sequence("a", [0.1, 0.2, 0.1, 0.9, 0.8, 0.9, 0.9])
    # two high scores before ignition: one false alarm; never detected after
    false_alarm = _sequence("b", [0.9, 0.9, 0.1, 0.1, 0.2, 0.1, 0.0])
    table = sequence_table(pd.concat([detected, false_alarm])).set_index("sequence_id")
    assert table.loc["a", "detected"] and table.loc["a", "false_alarms"] == 0
    assert table.loc["a", "time_to_detection_min"] == 1.0
    assert not table.loc["b", "detected"] and table.loc["b", "false_alarms"] == 1
    assert math.isnan(table.loc["b", "time_to_detection_min"])


def test_rule_restarts_at_ignition():
    # high before and after ignition: the false alarm does not hide the detection
    table = sequence_table(_sequence("c", [0.9] * 7))
    assert table.loc[0, "false_alarms"] == 1 and table.loc[0, "detected"]
    assert table.loc[0, "time_to_detection_min"] == 1.0  # k=2: second positive frame


def test_sequence_metrics():
    predictions = pd.concat(
        [
            _sequence("a", [0.1, 0.2, 0.1, 0.9, 0.8, 0.9, 0.9]),
            _sequence("b", [0.9, 0.9, 0.1, 0.1, 0.2, 0.1, 0.0]),
        ]
    )
    metrics = sequence_metrics(predictions)
    assert metrics["recall"] == 0.5 and metrics["precision"] == 0.5
    assert metrics["mean_time_to_detection_min"] == 1.0
    # one alarm over 2 sequences x 3 negative minutes = 6 minutes of camera time
    assert metrics["false_alarms_per_camera_day"] == pytest.approx(1 / (6 / 1440))
    assert false_alarms_per_camera_day(predictions) == metrics["false_alarms_per_camera_day"]


def test_time_to_detection_minutes():
    out = time_to_detection(pd.Series([120, np.nan]))
    assert out.iloc[0] == 2.0 and math.isnan(out.iloc[1])
