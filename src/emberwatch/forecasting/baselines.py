"""Reference baselines for next-day spread."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from emberwatch.forecasting.data.datacube import UNCERTAIN, ChannelStats, normalize

if TYPE_CHECKING:
    from sklearn.linear_model import LogisticRegression


def persistence_forecast(fire_mask: np.ndarray) -> np.ndarray:
    """Tomorrow = today: next-day probability equals the latest fire mask.

    Accepts H x W (single day) or T x H x W (time series, last day is used).
    Missing values (NaN or negative labels) are treated as no fire.
    """
    mask = np.asarray(fire_mask)
    if mask.ndim == 3:
        mask = mask[-1]
    if mask.ndim != 2:
        raise ValueError(f"expected H x W or T x H x W, got shape {fire_mask.shape}")
    prob = np.nan_to_num(mask.astype(np.float32), nan=0.0)
    return (prob > 0).astype(np.float32)


def neighbourhood_windows(x: np.ndarray, size: int = 3) -> np.ndarray:
    """View N x C x (H - size + 1) x (W - size + 1) x size x size of each pixel's neighbourhood.

    Only interior pixels have a full neighbourhood: the output is centred on the input
    without its `size // 2` border.
    """
    if size < 1 or size % 2 == 0:
        raise ValueError(f"size must be odd and positive, got {size}")
    return sliding_window_view(x, (size, size), axis=(-2, -1))


def neighbourhood_features(x: np.ndarray, size: int = 3) -> np.ndarray:
    """Features (N x H' x W' x C * size^2): channels of each interior pixel and its neighbours."""
    windows = neighbourhood_windows(x, size)
    n, c, h, w = windows.shape[:4]
    return windows.transpose(0, 2, 3, 1, 4, 5).reshape(n, h, w, c * size * size)


def sample_training_pixels(
    inputs: np.ndarray,
    target: np.ndarray,
    stats: ChannelStats,
    size: int = 3,
    max_pixels: int = 1_000_000,
    seed: int = 0,
    chunk_size: int = 128,
) -> tuple[np.ndarray, np.ndarray]:
    """Random interior pixels with a certain label: features (M x C * size^2), labels (M,).

    About `max_pixels` positions are drawn uniformly over all tiles, then pixels with an
    uncertain label are dropped, so the natural class balance is kept.
    """
    rng = np.random.default_rng(seed)
    n = len(target)
    r = size // 2
    height, width = target.shape[-2] - 2 * r, target.shape[-1] - 2 * r
    per_tile = int(np.ceil(max_pixels / n))
    features, labels = [], []
    for start in range(0, n, chunk_size):
        x = normalize(inputs[start : start + chunk_size], stats)
        y = np.asarray(target[start : start + chunk_size])
        m = len(y)
        tiles = np.repeat(np.arange(m), per_tile)
        rows = rng.integers(0, height, size=tiles.size)
        cols = rng.integers(0, width, size=tiles.size)
        label = y[tiles, rows + r, cols + r]
        keep = label != UNCERTAIN
        windows = neighbourhood_windows(x, size)
        # Advanced indices first: the result is M x C x size x size.
        chosen = windows[tiles[keep], :, rows[keep], cols[keep]]
        features.append(chosen.reshape(len(chosen), -1))
        labels.append((label[keep] > 0).astype(np.int8))
    return np.concatenate(features), np.concatenate(labels)


def padded_neighbourhood_features(day: np.ndarray, size: int = 3) -> np.ndarray:
    """Features (H x W x C * size^2) of a C x H x W day; image edges are repeated.

    Unlike `neighbourhood_features`, every pixel gets a prediction: WildfireSpreadTS metrics
    use all the pixels of the image.
    """
    r = size // 2
    padded = np.pad(day, ((0, 0), (r, r), (r, r)), mode="edge")
    return neighbourhood_features(padded[None], size)[0]


def sample_window_pixels(
    batches: Iterable[tuple[Any, Any, Any]],
    n_windows: int,
    size: int = 3,
    max_pixels: int = 1_000_000,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Random valid pixels of one-day windows, with the natural class balance.

    `batches` yields (inputs 1 x 1 x C x H x W, target 1 x H x W, valid 1 x H x W). Returns
    features (M x C * size^2) and labels (M,).
    """
    rng = np.random.default_rng(seed)
    per_window = int(np.ceil(max_pixels / n_windows))
    features, labels = [], []
    for x, target, valid in batches:
        day, target, valid = np.asarray(x[0, -1]), np.asarray(target[0]), np.asarray(valid[0])
        rows, cols = np.nonzero(valid)
        chosen = rng.integers(0, rows.size, size=per_window)
        rows, cols = rows[chosen], cols[chosen]
        features.append(padded_neighbourhood_features(day, size)[rows, cols])
        labels.append((target[rows, cols] > 0).astype(np.int8))
    return np.concatenate(features), np.concatenate(labels)


def fit_logistic_regression(x: np.ndarray, y: np.ndarray, **kwargs: Any) -> LogisticRegression:
    """Per-pixel logistic regression on flattened neighbourhood features (second baseline).

    Keyword arguments go to scikit-learn's `LogisticRegression` (defaults otherwise, as in
    the NDWS paper).
    """
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(**kwargs).fit(x, y)


def predict_logistic_regression(
    model: LogisticRegression,
    inputs: np.ndarray,
    stats: ChannelStats,
    size: int = 3,
    chunk_size: int = 64,
) -> np.ndarray:
    """Fire probability maps (N x H x W); the `size // 2` border, without features, is 0."""
    n, _, height, width = inputs.shape
    r = size // 2
    prob = np.zeros((n, height, width), dtype=np.float32)
    for start in range(0, n, chunk_size):
        x = normalize(inputs[start : start + chunk_size], stats)
        features = neighbourhood_features(x, size)
        m, h, w, f = features.shape
        p = model.predict_proba(features.reshape(-1, f))[:, 1].reshape(m, h, w)
        prob[start : start + m, r : height - r, r : width - r] = p
    return prob
