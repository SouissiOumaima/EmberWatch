import numpy as np
import pytest

from emberwatch.forecasting.baselines import persistence_forecast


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
