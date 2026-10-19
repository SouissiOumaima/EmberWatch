"""Export trained detector weights to ONNX."""

from __future__ import annotations

from pathlib import Path


def export(weights: str | Path, out: str | Path, imgsz: int = 640, opset: int = 17) -> Path:
    """Export YOLO weights to ONNX and return the output path."""
    raise NotImplementedError
