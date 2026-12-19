"""Checks of each incoming camera frame before detection (work package 1.8, robustness).

The specification (section 10) asks for no crash on missing frames, camera rotation or
night frames, and a degraded mode that is clearly signalled. `FrameGuard` looks at each
frame of a camera before the detector and returns one of these statuses:

- `ok`: the frame is scored as usual;
- `missing`: the frame could not be read (file absent or corrupt); nothing is scored;
- `invalid`: the array does not have the expected shape; nothing is scored;
- `dark`: mean brightness below `dark_mean` (night, dusk): the models were trained on
  daytime frames, so detection is suspended rather than run out of its domain;
- `flat`: almost uniform frame (`std` below `flat_std`: thick fog, blank or frozen sensor);
  nothing is scored;
- `gap`: more than `max_gap_s` since the previous usable frame: the frame is scored, but
  the history of the camera (M3 stack, alert rule) must be reset first;
- `moved`: the view shifted by `max_shift_px` or more since the previous usable frame
  (camera rotated or knocked): scored after a reset of the history, and the bearing of the
  alerts is no longer reliable until the camera is calibrated again.

The thresholds are checked on clean FIgLib frames with
`scripts/temporal_detection/robustness_test.py --calibrate` (no degraded status expected).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

USABLE = {"ok", "gap", "moved"}
RESET = {"gap", "moved"}
MESSAGES = {
    "missing": "frame missing or unreadable",
    "invalid": "frame with an unexpected size",
    "dark": "frame too dark (night): detection suspended",
    "flat": "uniform frame (fog, blank sensor): detection suspended",
    "gap": "gap in the frames: history reset",
    "moved": "camera view moved: history reset, bearing to check",
    "late": "worker late: older frame skipped",
}


@dataclass
class FrameCheckConfig:
    dark_mean: float = 25.0  # mean grey level (0-255) under which a frame is "dark"
    flat_std: float = 4.0  # standard deviation of the grey levels under which it is "flat"
    max_gap_s: float = 600.0  # 10 min without a usable frame resets the history
    max_shift_px: float = 32.0  # shift of the view, in pixels of the preprocessed frame
    step: int = 16  # the checks work on every 16th pixel (65 x 116 for 1040 x 1856)
    shape: tuple[int, int] | None = (1040, 1856)  # expected H x W, None: any


@dataclass
class FrameCheck:
    status: str
    mean: float | None = None
    std: float | None = None
    shift_px: float | None = None
    gap_s: float | None = None

    @property
    def usable(self) -> bool:
        return self.status in USABLE

    @property
    def reset(self) -> bool:
        return self.status in RESET


@dataclass
class _Last:
    grey: np.ndarray
    timestamp: datetime


@dataclass
class FrameGuard:
    config: FrameCheckConfig = field(default_factory=FrameCheckConfig)
    _last: dict[str, _Last] = field(default_factory=dict)

    def reset(self, camera_id: str) -> None:
        self._last.pop(camera_id, None)

    def check(self, camera_id: str, image: np.ndarray | None, timestamp: datetime) -> FrameCheck:
        cfg = self.config
        if image is None:
            return FrameCheck("missing")
        if (
            image.ndim != 3
            or image.shape[2] != 3
            or (cfg.shape is not None and image.shape[:2] != tuple(cfg.shape))
        ):
            return FrameCheck("invalid")
        grey = small_grey(image, cfg.step)
        mean, std = float(grey.mean()), float(grey.std())
        if mean < cfg.dark_mean:
            return FrameCheck("dark", mean, std)
        if std < cfg.flat_std:
            return FrameCheck("flat", mean, std)
        last = self._last.get(camera_id)
        self._last[camera_id] = _Last(grey, timestamp)
        if last is None:
            return FrameCheck("ok", mean, std)
        gap_s = (timestamp - last.timestamp).total_seconds()
        if gap_s > cfg.max_gap_s:
            return FrameCheck("gap", mean, std, gap_s=gap_s)
        dy, dx = view_shift(last.grey, grey)
        shift_px = float(np.hypot(dy, dx)) * cfg.step
        status = "moved" if shift_px >= cfg.max_shift_px else "ok"
        return FrameCheck(status, mean, std, shift_px=shift_px, gap_s=gap_s)


def small_grey(image: np.ndarray, step: int = 16) -> np.ndarray:
    """Grey levels of every `step`-th pixel (float32)."""
    return image[::step, ::step].astype(np.float32).mean(axis=2)


def view_shift(previous: np.ndarray, current: np.ndarray) -> tuple[float, float]:
    """Global translation (rows, columns) between two grey images, by phase correlation.

    Phase correlation keeps only the phase of the cross-power spectrum: a change of
    brightness or contrast does not move its peak, a translation of the scene does. A Hann
    window removes the edges; the peak is refined to a fraction of a pixel by a parabola.
    """
    h, w = previous.shape
    window = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    a = np.fft.fft2((previous - previous.mean()) * window)
    b = np.fft.fft2((current - current.mean()) * window)
    cross = a * np.conj(b)
    cross /= np.abs(cross) + 1e-9
    corr = np.fft.ifft2(cross).real
    py, px = np.unravel_index(int(np.argmax(corr)), corr.shape)

    def refine(minus: float, centre: float, plus: float) -> float:
        denominator = minus - 2 * centre + plus
        return 0.0 if denominator == 0 else 0.5 * (minus - plus) / denominator

    dy = py + refine(corr[(py - 1) % h, px], corr[py, px], corr[(py + 1) % h, px])
    dx = px + refine(corr[py, (px - 1) % w], corr[py, px], corr[py, (px + 1) % w])
    dy = dy - h if dy > h / 2 else dy
    dx = dx - w if dx > w / 2 else dx
    return float(dy), float(dx)
