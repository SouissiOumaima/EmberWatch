"""Work package 1.7: calibration, hysteresis rule, operating points (no deep learning)."""

import json

import numpy as np
import pandas as pd
import pytest

from emberwatch.common.persistence import KOfNAlertRule
from emberwatch.temporal_detection import calibrate_alert_rule as car
from emberwatch.temporal_detection.alert_rule import (
    AlertRuleConfig,
    HysteresisAlertRule,
    PlattCalibrator,
)
from emberwatch.temporal_detection.evaluate import sequence_metrics, sequence_table


def _alerts(rule, scores):
    return [i for i, s in enumerate(scores) if rule.update(s)]


@pytest.mark.parametrize(("k", "n"), [(1, 1), (2, 3), (2, 4), (3, 5)])
def test_hysteresis_without_gap_is_the_k_of_n_rule(k, n):
    rng = np.random.default_rng(k * 10 + n)
    for _ in range(50):
        scores = rng.random(60).tolist()
        assert _alerts(HysteresisAlertRule(k, n, 0.6), scores) == _alerts(
            KOfNAlertRule(k, n, 0.6), scores
        )


def test_lower_off_threshold_stops_repeated_alerts():
    # a score hovering around 0.6: the plain rule re-fires, the hysteresis rule does not
    scores = [0.7, 0.7, 0.55, 0.55, 0.55, 0.7, 0.7, 0.55, 0.55, 0.55, 0.7, 0.7]
    assert len(_alerts(HysteresisAlertRule(2, 3, 0.6), scores)) == 3
    assert len(_alerts(HysteresisAlertRule(2, 3, 0.6, off_threshold=0.4), scores)) == 1
    # it re-arms once the scores really fall
    later = [*scores, 0.1, 0.1, 0.1, 0.7, 0.7]
    assert len(_alerts(HysteresisAlertRule(2, 3, 0.6, off_threshold=0.4), later)) == 2


def test_hysteresis_rule_checks_its_thresholds():
    with pytest.raises(ValueError):
        HysteresisAlertRule(2, 3, on_threshold=0.5, off_threshold=0.6)
    with pytest.raises(ValueError):
        HysteresisAlertRule(4, 3)


def test_platt_recovers_a_known_calibration():
    rng = np.random.default_rng(0)
    z = rng.normal(0, 2, 20000)
    labels = rng.random(z.size) < 1 / (1 + np.exp(-z))
    # over-confident scores: logit doubled and shifted
    scores = 1 / (1 + np.exp(-(2 * z + 1)))
    cal = PlattCalibrator.fit(scores, labels)
    assert cal.a == pytest.approx(0.5, abs=0.05)
    assert cal.b == pytest.approx(-0.5, abs=0.1)
    assert car.calibration_error(cal(scores), labels) < car.calibration_error(scores, labels)


def test_platt_is_stable_on_saturated_scores():
    scores = np.r_[np.full(500, 0.9999), np.full(500, 1.0), np.full(1000, 0.01)]
    labels = np.r_[np.ones(800), np.zeros(200), np.zeros(1000)]
    cal = PlattCalibrator.fit(scores, labels)
    assert np.isfinite([cal.a, cal.b]).all()
    p = cal(scores)
    assert np.all((p > 0) & (p < 1))


def test_raw_threshold_inverts_the_calibration():
    cal = PlattCalibrator(0.45, -0.2)
    for prob in (0.1, 0.5, 0.9, 0.995):
        raw = cal.raw_threshold(prob)
        assert float(cal(np.array([raw]))[0]) == pytest.approx(prob, abs=1e-6)


def _frames(seq_scores: dict[str, tuple[list[float], list[float]]]) -> pd.DataFrame:
    rows = []
    for sid, (before, after) in seq_scores.items():
        scores = [*before, *after]
        start = pd.Timestamp("2026-01-01", tz="UTC")
        for i, score in enumerate(scores):
            offset = (i - len(before)) * 60
            rows.append({"sequence_id": sid, "camera_id": sid, "offset_s": offset,
                         "timestamp": (start + pd.Timedelta(minutes=i)).isoformat(),
                         "label": int(offset >= 0), "score": score})  # fmt: skip
    return pd.DataFrame(rows)


def test_config_on_raw_scores_matches_the_calibrated_run():
    frames = _frames({
        "a": ([0.2, 0.7, 0.8, 0.2, 0.1], [0.3, 0.9, 0.9, 0.95]),
        "b": ([0.1, 0.1, 0.2], [0.2, 0.4, 0.8, 0.85]),
    })  # fmt: skip
    cal = PlattCalibrator(0.8, 0.3)
    config = AlertRuleConfig(2, 3, 0.7, 0.5, calibration_a=cal.a, calibration_b=cal.b)
    on_raw = sequence_table(frames, rule=config.build)
    on_cal = sequence_table(car.calibrated(frames, cal), rule=car._factory(config))
    pd.testing.assert_frame_equal(on_raw, on_cal)


def test_fast_sweep_matches_sequence_table():
    rng = np.random.default_rng(1)
    frames = _frames({f"s{i}": (rng.random(30).tolist(), rng.random(20).tolist())
                      for i in range(6)})  # fmt: skip
    for config in car.rule_grid(on_probabilities=(0.4, 0.7), off_drops=(0.0, 0.2)):
        fast = car._fast_table(car._split_sequences(frames), config)
        slow = sequence_table(frames, rule=car._factory(config))[fast.columns]
        pd.testing.assert_frame_equal(fast, slow, check_dtype=False)


def test_continuous_rule_can_miss_a_fire_behind_a_latched_false_alarm():
    frames = _frames({"a": ([0.1, 0.9, 0.9], [0.9, 0.9, 0.9])})
    restarted = sequence_metrics(frames, 2, 3, 0.5)
    live = sequence_metrics(frames, 2, 3, 0.5, continuous=True)
    assert restarted["recall"] == 1.0 and live["recall"] == 0.0
    assert restarted["false_alarms"] == live["false_alarms"] == 1


def test_choose_respects_the_budget_and_prefers_detection():
    curve = pd.DataFrame([
        {"k": 2, "n": 3, "on": 0.5, "off": np.nan, "recall": 0.9, "f1": 0.8,
         "false_alarms_per_camera_day": 8.0, "false_alarms": 16,
         "mean_time_to_detection_min": 5.0},
        {"k": 2, "n": 3, "on": 0.7, "off": np.nan, "recall": 0.8, "f1": 0.85,
         "false_alarms_per_camera_day": 4.0, "false_alarms": 8,
         "mean_time_to_detection_min": 7.0},
        {"k": 2, "n": 4, "on": 0.7, "off": 0.5, "recall": 0.8, "f1": 0.85,
         "false_alarms_per_camera_day": 3.0, "false_alarms": 6,
         "mean_time_to_detection_min": 6.0},
    ])  # fmt: skip
    assert car.choose(curve, "budget", 5)["off"] == 0.5  # same recall, earlier
    assert car.choose(curve, "budget", 10)["recall"] == 0.9
    with pytest.raises(ValueError):
        car.choose(curve, "budget", 1)


def test_end_to_end_report(tmp_path):
    rng = np.random.default_rng(2)

    def split(n_seq):
        return _frames({
            f"s{i}": ((rng.random(25) * 0.6).tolist(), (0.3 + rng.random(15) * 0.7).tolist())
            for i in range(n_seq)
        })  # fmt: skip

    val, test = tmp_path / "val.csv", tmp_path / "test.csv"
    split(8).to_csv(val, index=False)
    split(8).to_csv(test, index=False)
    out = tmp_path / "out"
    assert car.main(["--model", "m", str(val), str(test), "--out", str(out), "--no-plots"]) == 0
    report = json.loads((out / "alert_rules.json").read_text())["m"]
    assert "best_f1" in report["operating_points"]
    point = report["operating_points"]["best_f1"]
    assert {"val", "test", "test_95ci", "test_continuous", "rule"} <= set(point)
    assert (out / "tradeoff_m_val.csv").exists()
    config = AlertRuleConfig(**point["rule"])
    assert config.build().k == point["rule"]["k"]
