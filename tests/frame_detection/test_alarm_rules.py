import numpy as np
import pandas as pd
import pytest

from emberwatch.common.persistence import KOfNAlertRule
from emberwatch.frame_detection import alarm_rules as ar
from emberwatch.frame_detection.persistence_baseline import persistence_scores


def box(x, conf, y=100.0, size=40.0):
    return [x, y, x + size, y + size, conf]


def frames_of(*per_frame):
    return [np.asarray(b, dtype=float).reshape(-1, 5) for b in per_frame]


def random_boxes(rng, n_frames):
    out = []
    for _ in range(n_frames):
        m = rng.integers(0, 3)
        out.append(
            np.asarray(
                [
                    box(float(rng.integers(0, 4)) * 30, float(rng.uniform(0.05, 0.6)))
                    for _ in range(m)
                ]
            ).reshape(-1, 5)
        )
    return out


def best(b):
    return float(b[:, 4].max()) if len(b) else 0.0


@pytest.mark.parametrize("k,n,tau", [(2, 5, 0.1534), (3, 5, 0.25), (2, 3, 0.2), (1, 1, 0.3)])
def test_baseline_alarms_are_the_shared_k_of_n_rule(k, n, tau):
    rng = np.random.default_rng(k * 10 + n)
    boxes = random_boxes(rng, 300)
    shared = KOfNAlertRule(k=k, n=n, threshold=tau)
    expected = [i for i, b in enumerate(boxes) if shared.update(best(b))]
    assert ar.alarms(boxes, ar.AlarmRule(tau, tau, k, n)) == expected


@pytest.mark.parametrize("k,n,tau", [(2, 5, 0.1534), (3, 5, 0.25), (2, 3, 0.2)])
def test_baseline_frame_decisions_are_the_persistence_score(k, n, tau):
    rng = np.random.default_rng(n)
    boxes = random_boxes(rng, 300)
    expected = persistence_scores([best(b) for b in boxes], k, n) >= tau
    np.testing.assert_array_equal(ar.frame_decisions(boxes, ar.AlarmRule(tau, tau, k, n)), expected)


def test_hysteresis_holds_the_alarm_and_avoids_a_second_one():
    # hit, hit (alarm), then weak boxes, then a gap of 3 frames below tau_on, then hits again
    seq = frames_of([box(0, 0.5)], [box(0, 0.5)], [box(0, 0.12)], [box(0, 0.12)], [box(0, 0.12)],
                    [box(0, 0.5)], [box(0, 0.5)])  # fmt: skip
    plain = ar.AlarmRule(0.3, 0.3, 2, 3)
    held = ar.AlarmRule(0.3, 0.1, 2, 3)
    assert ar.alarms(seq, plain) == [1, 6]  # re-armed after 3 frames below 0.3
    assert ar.alarms(seq, held) == [1]  # still held by the boxes >= 0.1
    assert ar.frame_decisions(seq, held).tolist() == [False, True, True, True, True, True, True]


def test_spatial_coherence_needs_overlapping_boxes():
    apart = frames_of([box(0, 0.5)], [box(500, 0.5)])
    together = frames_of([box(0, 0.5)], [box(10, 0.5)])
    rule = ar.AlarmRule(0.3, 0.3, 2, 2, spatial=True)
    assert ar.alarms(apart, rule) == []
    assert ar.alarms(together, rule) == [1]
    assert ar.alarms(apart, ar.AlarmRule(0.3, 0.3, 2, 2)) == [1]


def test_fixed_detections_are_dropped_only_with_enough_memory():
    times = np.arange(40) * 60.0
    boxes = frames_of(*[[box(0, 0.4)] for _ in range(40)])
    kept = ar.suppress_fixed(times, boxes, presence=0.6)
    # frames 0 to 18 have fewer than 10 frames between 30 and 10 minutes before: kept
    assert all(len(kept[i]) == 1 for i in range(19))
    assert all(len(kept[i]) == 0 for i in range(19, 40))
    # a new box elsewhere is kept
    boxes[30] = np.vstack([boxes[30], [box(600, 0.4)]])
    kept = ar.suppress_fixed(times, boxes, presence=0.6)
    assert kept[30][:, 0].tolist() == [600.0]


def test_rule_outputs_never_depend_on_future_frames():
    rng = np.random.default_rng(3)
    boxes = random_boxes(rng, 120)
    times = np.arange(120) * 60.0
    rule = ar.AlarmRule(0.25, 0.1, 2, 5, spatial=True, fixed_presence=0.3)
    full = ar.frame_decisions(ar.suppress_fixed(times, boxes, 0.3), rule)
    cut = ar.frame_decisions(ar.suppress_fixed(times[:70], boxes[:70], 0.3), rule)
    np.testing.assert_array_equal(full[:70], cut)


def _cache(offsets):
    rows = []
    for i, offset in enumerate(offsets):
        conf = 0.5 if i % 7 in (0, 1) else 0.0
        boxes = f"[[0, 0, 40, 40, {conf}]]" if conf else "[]"
        rows.append(
            {
                "sequence_id": "s1",
                "timestamp": pd.Timestamp("2020-01-01", tz="UTC") + pd.Timedelta(minutes=i),
                "offset_s": offset,
                "label": int(offset >= 0),
                "boxes": boxes,
            }
        )
    return pd.DataFrame(rows)


def test_rule_never_reads_ignition_offset_or_label():
    rule = ar.AlarmRule(0.3, 0.1, 2, 3, spatial=True, fixed_presence=0.6)
    a = ar.prepare(_cache([60 * (i - 20) for i in range(40)]))[0]
    b = ar.prepare(_cache([60 * (i - 5) for i in range(40)]))[0]
    boxes_a = ar.suppress_fixed(a["times_s"], a["boxes"], 0.6)
    boxes_b = ar.suppress_fixed(b["times_s"], b["boxes"], 0.6)
    np.testing.assert_array_equal(
        ar.frame_decisions(boxes_a, rule), ar.frame_decisions(boxes_b, rule)
    )


def test_summarize_and_bootstrap_of_identical_rules():
    seqs = ar.prepare(_cache([60 * (i - 20) for i in range(40)]))
    records = ar.sequence_records(seqs, ar.AlarmRule(0.3, 0.3, 2, 3))
    summary = ar.summarize(records)
    assert summary["n_sequences"] == 1 and summary["false_alarms"] >= 1
    intervals = ar.bootstrap(records, records, n_boot=50)
    assert intervals["relative_change_false_alarms"] == [0.0, 0.0]


def test_choose_keeps_recall_and_detections_then_fewest_false_alarms():
    baseline = {"recall": 0.70, "detected": 66, "false_alarms_per_camera_day": 22.9}
    rows = [
        ("lower recall", 0.69, 70, 5.0, 0),
        ("fewer detected", 0.75, 65, 6.0, 0),
        ("complex", 0.71, 66, 15.0, 2),
        ("simple", 0.71, 66, 15.0, 1),
    ]
    table = pd.DataFrame(
        rows, columns=["name", "recall", "detected", "false_alarms_per_camera_day", "components"]
    ).assign(median_delay_min=3.0)
    assert ar.choose(table, baseline)["name"] == "simple"
    worse = table.assign(false_alarms_per_camera_day=30.0)
    assert ar.choose(worse, baseline) is None


def test_grid_of_the_protocol_has_216_rules():
    rules = ar.grid(
        [0.1534, 0.20, 0.25, 0.30], [0.10, 0.05], [(2, 5), (3, 5), (2, 3)], [False, True],
        [None, 0.3, 0.6],
    )  # fmt: skip
    assert len(rules) == 216
    assert ar.AlarmRule(0.1534, 0.1534, 2, 5) in rules


def test_invalid_rules_are_refused():
    with pytest.raises(ValueError):
        ar.AlarmRule(0.2, 0.3, 2, 5)
    with pytest.raises(ValueError):
        ar.AlarmRule(0.2, 0.1, 6, 5)
