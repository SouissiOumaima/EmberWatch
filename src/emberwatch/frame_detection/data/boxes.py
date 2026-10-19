"""Conversion of D-Fire and HPWREN smoke boxes to a single YOLO dataset."""

from __future__ import annotations

from pathlib import Path

from emberwatch.common.contracts import Box


def yolo_to_box(line: str, width: int, height: int) -> tuple[int, Box]:
    """Parse a YOLO label line `cls cx cy w h` (normalised) into a class id and a pixel box."""
    cls, cx, cy, w, h = line.split()
    cx, cy, w, h = float(cx) * width, float(cy) * height, float(w) * width, float(h) * height
    return int(cls), Box(x1=cx - w / 2, y1=cy - h / 2, x2=cx + w / 2, y2=cy + h / 2)


def convert_dfire(src: str | Path, dst: str | Path, keep_classes: tuple[int, ...] = (0,)) -> int:
    """Copy D-Fire images and keep only the smoke class; returns the number of images written."""
    raise NotImplementedError


def convert_hpwren(src: str | Path, dst: str | Path) -> int:
    """Convert HPWREN smoke annotations to YOLO format; returns the number of images written."""
    raise NotImplementedError


def write_dataset_yaml(root: str | Path, names: tuple[str, ...] = ("smoke",)) -> Path:
    """Write the Ultralytics dataset YAML for the merged dataset."""
    raise NotImplementedError
