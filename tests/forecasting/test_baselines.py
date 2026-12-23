import numpy as np
import pytest

from emberwatch.forecasting.baselines import (
    neighbourhood_features,
    persistence_forecast,
    sample_training_pixels,
)
from emberwatch.forecasting.data.datacube import ChannelStats


def test_persistence_returns_input_mask():
    mask = np.zeros((64, 64), dtype=np.float32)
    mask[20:30, 10:15] = 1
    np.testing.assert_array_equal(persistence_forecast(mask), mask)


def test_persistence_uses_last_day():
    series = np.zeros((5, 8, 8))
    series[-1, 2, 3] = 1
    series[0, 5, 5] = 1
    out = persistence_forecast(series)
    assert out.shape == (8, 8)
    assert out[2, 3] == 1 and out[5, 5] == 0


def test_persistence_treats_missing_as_no_fire():
    mask = np.array([[1, -1], [np.nan, 0]])
    np.testing.assert_array_equal(persistence_forecast(mask), [[1, 0], [0, 0]])


def test_persistence_rejects_bad_shape():
    with pytest.raises(ValueError):
        persistence_forecast(np.zeros(10))


def _identity_stats(n_channels: int) -> ChannelStats:
    names = [f"c{i}" for i in range(n_channels)]
    none = [None] * n_channels
    return ChannelStats(names, names, none, none, none, none, [0.0] * n_channels,
                        [1.0] * n_channels, [0.0] * n_channels)  # fmt: skip


def test_neighbourhood_features_layout():
    x = np.arange(2 * 4 * 4, dtype=np.float32).reshape(1, 2, 4, 4)
    features = neighbourhood_features(x, size=3)
    assert features.shape == (1, 2, 2, 18)
    # Pixel (1, 1): channel 0 window first, then channel 1, each row by row.
    np.testing.assert_array_equal(features[0, 0, 0, :9], x[0, 0, 0:3, 0:3].ravel())
    np.testing.assert_array_equal(features[0, 0, 0, 9:], x[0, 1, 0:3, 0:3].ravel())
    assert neighbourhood_features(x, size=1).shape == (1, 4, 4, 2)
    with pytest.raises(ValueError):
        neighbourhood_features(x, size=2)


def test_sample_training_pixels_skips_uncertain_labels():
    rng = np.random.default_rng(0)
    inputs = rng.normal(size=(10, 2, 8, 8)).astype(np.float32)
    target = rng.choice([-1, 0, 1], size=(10, 8, 8)).astype(np.int8)
    x, y = sample_training_pixels(inputs, target, _identity_stats(2), size=3, max_pixels=400)
    assert x.shape[1] == 18 and len(x) == len(y)
    assert 0 < len(y) <= 400 and set(np.unique(y)) <= {0, 1}
    # Each sampled feature vector holds the centre pixel value: it must exist in the data.
    centres = x[:, 4]
    assert np.isin(centres, inputs[:, 0, 1:-1, 1:-1]).all()


def test_logistic_regression_beats_chance_on_learnable_data():
    pytest.importorskip("sklearn")
    from emberwatch.forecasting.baselines import (
        fit_logistic_regression,
        predict_logistic_regression,
    )
    from emberwatch.forecasting.evaluate import spread_metrics

    rng = np.random.default_rng(0)
    inputs = rng.normal(size=(40, 1, 10, 10)).astype(np.float32)
    target = (inputs[:, 0] > 1.0).astype(np.int8)
    stats = _identity_stats(1)
    x, y = sample_training_pixels(inputs, target, stats, size=3, max_pixels=3000)
    model = fit_logistic_regression(x, y)
    prob = predict_logistic_regression(model, inputs, stats, size=3)
    assert prob.shape == target.shape
    assert (prob[:, 0] == 0).all()  # border without full neighbourhood
    metrics = spread_metrics(prob[:, 1:-1, 1:-1], target[:, 1:-1, 1:-1])
    assert metrics["ap"] > 0.9


def test_evaluate_baselines_end_to_end(ndws_config):
    pytest.importorskip("sklearn")
    from emberwatch.forecasting.evaluate import evaluate_baselines

    rows = evaluate_baselines(ndws_config, log=lambda _: None)
    assert [(r["model"], r["split"]) for r in rows] == [
        ("persistence", "eval"), ("persistence", "test"),
        ("logistic_regression", "eval"), ("logistic_regression", "test"),
    ]  # fmt: skip
    for row in rows:
        assert 0 <= row["ap"] <= 1 and row["n_pixels"] > 0
        assert row["border"] == 1
