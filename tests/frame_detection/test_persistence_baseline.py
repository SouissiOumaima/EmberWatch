import numpy as np
import pandas as pd
import pytest

from emberwatch.common.persistence import first_alert_index
from emberwatch.frame_detection.persistence_baseline import (
    I4_COLUMNS,
    add_persistence,
    average_precision,
    best_f1_threshold,
    best_in_grid,
    evaluate,
    frame_metrics,
    persistence_scores,
    select_on_val,
    to_i4,
)

RNG = np.random.default_rng(0)


def _brute_force(scores, k, n):
    out = []
    for t in range(len(scores)):
        window = list(scores[max(0, t - n + 1) : t + 1])
        window += [0.0] * (n - len(window))
        out.append(sorted(window, reverse=True)[k - 1])
    return np.array(out)


@pytest.mark.parametrize(("k", "n"), [(1, 1), (1, 3), (2, 3), (3, 3), (2, 5)])
def test_persistence_scores_match_brute_force(k, n):
    scores = RNG.random(40)
    np.testing.assert_allclose(persistence_scores(scores, k, n), _brute_force(scores, k, n))


@pytest.mark.parametrize(("k", "n"), [(1, 1), (2, 3), (3, 4), (2, 5)])
@pytest.mark.parametrize("tau", [0.3, 0.6, 0.9])
def test_threshold_on_score_equals_the_shared_k_of_n_rule(k, n, tau):
    for _ in range(20):
        scores = RNG.random(30).tolist()
        fired = np.flatnonzero(persistence_scores(scores, k, n) >= tau)
        expected = first_alert_index(scores, k=k, n=n, threshold=tau)
        assert (int(fired[0]) if len(fired) else None) == expected


def test_persistence_score_is_online():
    scores = RNG.random(30)
    changed = scores.copy()
    changed[20:] = RNG.random(10)  # rewrite the future
    np.testing.assert_array_equal(
        persistence_scores(scores, 2, 4)[:20], persistence_scores(changed, 2, 4)[:20]
    )


def test_persistence_rejects_bad_k_n():
    with pytest.raises(ValueError):
        persistence_scores([0.1], 3, 2)


def test_best_f1_threshold_matches_brute_force():
    labels = RNG.integers(0, 2, 200)
    scores = np.round(np.clip(labels * 0.3 + RNG.random(200) * 0.7, 0, 1), 2)
    tau, f1 = best_f1_threshold(labels, scores)
    brute = max(
        (frame_metrics(labels, scores >= t)["f1"], t) for t in np.unique(scores[scores > 0])
    )
    assert f1 == pytest.approx(brute[0])
    assert frame_metrics(labels, scores >= tau)["f1"] == pytest.approx(f1)


def test_average_precision_known_value():
    # same example as the scikit-learn documentation: AP = 0.8333
    assert average_precision([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == pytest.approx(0.8333, 1e-3)


def _frames(scores_by_seq):
    rows = []
    for seq, scores in scores_by_seq.items():
        for i, s in enumerate(scores):
            offset = (i - len(scores) // 2) * 60
            rows.append(
                {
                    "sequence_id": seq,
                    "fire_id": seq[:13],
                    "camera_id": "rm-w-mobo-c",
                    "timestamp": f"2020-06-08T10:{i:02d}:00Z",
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "score": s,
                }
            )
    return pd.DataFrame(rows)


def test_select_on_val_prefers_persistence_against_isolated_false_alarms():
    # isolated high scores before ignition, steady scores after: k-of-n removes the spikes
    val = _frames(
        {
            "a": [0.0, 0.9, 0.0, 0.0, 0.9, 0.0, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6],
            "b": [0.9, 0.0, 0.0, 0.9, 0.0, 0.0, 0.7, 0.7, 0.7, 0.7, 0.7, 0.7],
        }
    )
    best, grid = select_on_val(val, max_n=3)
    assert len(grid) == 6
    assert best.k >= 2  # the isolated spikes are never 2 in a window
    assert best.val_f1 > grid.query("k == 1 and n == 1")["val_f1"].item()
    top = grid.sort_values("val_f1", ascending=False).iloc[0]
    assert best.val_f1 == top.val_f1


def test_best_in_grid_respects_min_k_and_ties():
    grid = pd.DataFrame(
        [
            {"k": 1, "n": 5, "threshold": 0.3, "val_f1": 0.80},
            {"k": 2, "n": 5, "threshold": 0.2, "val_f1": 0.75},
            {"k": 2, "n": 3, "threshold": 0.2, "val_f1": 0.75},
            {"k": 3, "n": 3, "threshold": 0.1, "val_f1": 0.70},
        ]
    )
    assert (best_in_grid(grid).k, best_in_grid(grid).n) == (1, 5)
    best = best_in_grid(grid, min_k=2)
    assert (best.k, best.n, best.val_f1) == (2, 3, 0.75)  # tie: smallest n
    with pytest.raises(ValueError):
        best_in_grid(grid, min_k=4)


def test_select_on_val_min_k_keeps_the_full_grid():
    val = _frames({"a": [0.0, 0.9, 0.0, 0.6, 0.6, 0.6], "b": [0.9, 0.0, 0.0, 0.7, 0.7, 0.7]})
    best, grid = select_on_val(val, max_n=3, min_k=2)
    assert len(grid) == 6 and best.k >= 2


def test_evaluate_and_i4_export():
    raw = _frames({"a": [0.1, 0.2, 0.8, 0.9], "b": [0.7, 0.1, 0.1, 0.9]})
    metrics = evaluate(raw, 1, 1, 0.5)
    assert (metrics["tp"], metrics["fp"], metrics["fn"]) == (3, 1, 1)
    assert metrics["false_alarm_rate"] == 0.5 and metrics["detection_rate"] == 1.0
    # 1 alert over 2 sequences x 2 negative frames, each standing for 1 minute: 4 minutes
    assert metrics["false_alarms_per_camera_day"] == pytest.approx(1 / (4 * 60 / 86400))
    assert metrics["median_delay_min"] == pytest.approx(0.5)  # a: +0 min, b: +1 min

    frames = add_persistence(raw, 1, 1)

    i4 = to_i4(frames, "yolo-smoke-sahi-k1of1@0.1")
    assert tuple(i4.columns) == I4_COLUMNS
    assert (i4["schema_version"] == "1.0").all()


def test_i4_export_rejects_inconsistent_labels():
    frames = add_persistence(_frames({"a": [0.1, 0.9]}), 1, 1)
    frames.loc[0, "label"] = 1
    with pytest.raises(ValueError, match="label"):
        to_i4(frames, "m")
