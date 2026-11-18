"""Sliced (SAHI) inference for small, distant smoke on high-resolution frames.

The frame is cut into overlapping `slice_size` tiles, each tile goes through the YOLO
detector, a full-frame pass is added for large plumes, and the boxes are merged back
into original-frame pixels. Frames must be RGB (as returned by
`emberwatch.temporal_detection.data.figlib.load_frame`).
"""

from __future__ import annotations

import functools
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np

from emberwatch.common.contracts import Box

Detection = tuple[Box, float]


@functools.lru_cache(maxsize=4)
def load_detection_model(weights: str, conf: float = 0.25, device: str | None = None) -> Any:
    """Load (once per weights / conf / device) a SAHI wrapper around the YOLO weights."""
    from sahi import AutoDetectionModel

    if device is None:
        import torch

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
    return AutoDetectionModel.from_pretrained(
        model_type="ultralytics",
        model_path=str(weights),
        confidence_threshold=conf,
        device=device,
    )


def _predict(
    model: Any, image: np.ndarray, slice_size: int, overlap: float
) -> list[tuple[float, float, float, float, float]]:
    """Run SAHI and return raw (x1, y1, x2, y2, score) tuples in original pixels."""
    from sahi.predict import get_sliced_prediction

    result = get_sliced_prediction(
        image,
        model,
        slice_height=slice_size,
        slice_width=slice_size,
        overlap_height_ratio=overlap,
        overlap_width_ratio=overlap,
        perform_standard_pred=True,  # full-frame pass for plumes larger than a slice
        # SAHI forces NMS / IoU anyway at low confidence thresholds; make it explicit
        postprocess_type="NMS",
        postprocess_match_metric="IOU",
        postprocess_match_threshold=0.5,
        verbose=0,
    )
    return [(*p.bbox.to_xyxy(), float(p.score.value)) for p in result.object_prediction_list]


def to_detections(
    raw: Iterable[tuple[float, float, float, float, float]], width: int, height: int
) -> list[Detection]:
    """Clip raw boxes to the frame, drop empty ones, sort by decreasing confidence."""
    detections = []
    for x1, y1, x2, y2, score in raw:
        x1, x2 = float(np.clip(x1, 0, width)), float(np.clip(x2, 0, width))
        y1, y2 = float(np.clip(y1, 0, height)), float(np.clip(y2, 0, height))
        if x2 <= x1 or y2 <= y1:
            continue
        detections.append((Box(x1=x1, y1=y1, x2=x2, y2=y2), float(score)))
    return sorted(detections, key=lambda d: d[1], reverse=True)


def frame_score(detections: Iterable[Detection]) -> float:
    """Single-frame smoke score: confidence of the best box, 0 when there is none."""
    return max((score for _, score in detections), default=0.0)


def detect_sliced(
    image: np.ndarray,
    weights: str | Path,
    slice_size: int = 640,
    overlap: float = 0.2,
    conf: float = 0.25,
    device: str | None = None,
) -> list[Detection]:
    """Run sliced detection on one RGB frame; returns (box in original pixels, confidence) pairs.

    Pairs are sorted by decreasing confidence. The model is loaded once and cached.
    """
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError(f"expected an RGB H x W x 3 frame, got shape {image.shape}")
    if not 0.0 <= overlap < 1.0:
        raise ValueError("overlap must be in [0, 1)")
    model = load_detection_model(str(weights), conf, device)
    height, width = image.shape[:2]
    return to_detections(_predict(model, image, slice_size, overlap), width, height)
