"""Conversion of D-Fire and HPWREN smoke boxes to a single YOLO dataset."""

from __future__ import annotations

import os
import shutil
import zlib
from pathlib import Path

from emberwatch.common.contracts import Box

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
VAL_FRACTION_MODULO = 10  # about 1 train image out of 10 goes to validation


def yolo_to_box(line: str, width: int, height: int) -> tuple[int, Box]:
    """Parse a YOLO label line `cls cx cy w h` (normalised) into a class id and a pixel box.

    The box is clipped to the image (borders can land a hair outside through float rounding,
    and some D-Fire labels overflow). A box with nothing left inside the image raises a
    ValueError naming the line, rather than an unclear validation error of `Box`.
    """
    cls, cx, cy, w, h = line.split()
    cx, cy, w, h = float(cx) * width, float(cy) * height, float(w) * width, float(h) * height
    x1, x2 = min(max(cx - w / 2, 0.0), width), min(max(cx + w / 2, 0.0), width)
    y1, y2 = min(max(cy - h / 2, 0.0), height), min(max(cy + h / 2, 0.0), height)
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"YOLO box outside the {width}x{height} image: {line.strip()!r}")
    return int(cls), Box(x1=x1, y1=y1, x2=x2, y2=y2)


def box_to_yolo(cls: int, box: Box, width: int, height: int) -> str:
    """Format a pixel box as a YOLO label line `cls cx cy w h`, normalised by the image size."""
    x1, y1 = max(box.x1, 0.0), max(box.y1, 0.0)
    x2, y2 = min(box.x2, width), min(box.y2, height)
    cx, cy = (x1 + x2) / 2 / width, (y1 + y2) / 2 / height
    w, h = (x2 - x1) / width, (y2 - y1) / height
    return f"{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def _link_or_copy(src: Path, dst: Path) -> None:
    """Hard-link `src` to `dst` (no extra disk space), or copy it if linking is not possible.

    Linking fails across drives or on file systems without hard links; the copy keeps the
    pipeline working there. Images are never edited in place, so sharing the data is safe.
    """
    dst.unlink(missing_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def clip_yolo_box(cx: float, cy: float, w: float, h: float) -> tuple[float, ...] | None:
    """Clip a normalised `cx cy w h` box to the image, i.e. its corners to [0, 1].

    Clipping the corners (not each value) keeps the visible part of a box that spills over
    an edge: a D-Fire box with w = 1.03 centred at 0.505 becomes x in [0, 1], w = 1.
    Returns None when nothing of the box is left inside the image.
    """
    x1, x2 = max(cx - w / 2, 0.0), min(cx + w / 2, 1.0)
    y1, y2 = max(cy - h / 2, 0.0), min(cy + h / 2, 1.0)
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


def _keep_labels(label_path: Path, keep_classes: tuple[int, ...]) -> list[str]:
    """Return the label lines of the kept classes, with class ids renumbered from 0.

    Lines already inside the image are copied verbatim; boxes spilling over an edge (a few
    D-Fire labels reach 1.056) are clipped to it, and boxes fully outside are dropped.
    """
    if not label_path.exists():
        return []
    kept = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) != 5 or int(parts[0]) not in keep_classes:
            continue
        cls = str(keep_classes.index(int(parts[0])))
        cx, cy, w, h = map(float, parts[1:])
        inside = 0 <= cx - w / 2 and cx + w / 2 <= 1 and 0 <= cy - h / 2 and cy + h / 2 <= 1
        if inside:
            kept.append(" ".join([cls, *parts[1:]]))
            continue
        clipped = clip_yolo_box(cx, cy, w, h)
        if clipped is not None:
            kept.append(" ".join([cls, *(f"{v:.6f}" for v in clipped)]))
    return kept


def convert_dfire(
    src: str | Path,
    dst: str | Path,
    keep_classes: tuple[int, ...] = (0,),
    seed: int = 0,
) -> int:
    """Copy D-Fire images and keep only the smoke class; returns the number of images written.

    Images are hard-linked rather than duplicated when source and destination share a drive.

    Images without a kept box are copied with an empty label file: they are the negatives that
    teach the model not to fire on clouds or haze. If the source already has a `val` folder it
    is kept as is (no train/val leak); otherwise a validation split is carved out of `train`
    from a hash of `seed` and the file name, so it is the same on every run. `test` is left
    untouched.
    """
    src, dst = Path(src), Path(dst)
    has_val = any(p.parent.name == "val" for p in src.rglob("images"))
    written = 0
    for images_dir in sorted(src.rglob("images")):
        labels_dir = images_dir.parent / "labels"
        if not labels_dir.is_dir():
            continue
        for image in sorted(images_dir.iterdir()):
            if image.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            split = images_dir.parent.name
            carve = split == "train" and not has_val
            if carve and zlib.crc32(f"{seed}:{image.stem}".encode()) % VAL_FRACTION_MODULO == 0:
                split = "val"
            name = f"dfire_{image.stem}"
            (dst / "images" / split).mkdir(parents=True, exist_ok=True)
            (dst / "labels" / split).mkdir(parents=True, exist_ok=True)
            _link_or_copy(image, dst / "images" / split / f"{name}{image.suffix.lower()}")
            kept = _keep_labels(labels_dir / f"{image.stem}.txt", keep_classes)
            text = "\n".join(kept) + ("\n" if kept else "")
            (dst / "labels" / split / f"{name}.txt").write_text(text, encoding="utf-8")
            written += 1
    return written


def split_counts(root: str | Path) -> dict[str, int]:
    """Number of images in each split under `root/images`."""
    images = Path(root) / "images"
    if not images.is_dir():
        return {}
    return {
        d.name: sum(p.suffix.lower() in IMAGE_SUFFIXES for p in d.iterdir())
        for d in sorted(images.iterdir())
        if d.is_dir()
    }


def box_counts(root: str | Path, names: tuple[str, ...] = ("smoke",)) -> dict[str, dict[str, int]]:
    """Per split, the number of boxes of each class and of images without any box."""
    labels = Path(root) / "labels"
    counts: dict[str, dict[str, int]] = {}
    if not labels.is_dir():
        return counts
    for split_dir in sorted(d for d in labels.iterdir() if d.is_dir()):
        split = {name: 0 for name in names} | {"negative_images": 0}
        for label in split_dir.glob("*.txt"):
            lines = label.read_text(encoding="utf-8").split("\n")
            ids = [int(line.split()[0]) for line in lines if line.strip()]
            if not ids:
                split["negative_images"] += 1
            for cls in ids:
                split[names[cls]] += 1
        counts[split_dir.name] = split
    return counts


def split_overlap(root: str | Path) -> dict[str, list[str]]:
    """File stems found in more than one split under `root/images`, mapped to their splits."""
    seen: dict[str, list[str]] = {}
    images = Path(root) / "images"
    if images.is_dir():
        for split_dir in sorted(d for d in images.iterdir() if d.is_dir()):
            for image in split_dir.iterdir():
                if image.suffix.lower() in IMAGE_SUFFIXES:
                    seen.setdefault(image.stem, []).append(split_dir.name)
    return {stem: splits for stem, splits in seen.items() if len(splits) > 1}


def convert_hpwren(src: str | Path, dst: str | Path) -> int:
    """Convert HPWREN smoke annotations to YOLO format; returns the number of images written."""
    raise NotImplementedError


def write_dataset_yaml(root: str | Path, names: tuple[str, ...] = ("smoke",)) -> Path:
    """Write the Ultralytics dataset YAML for the merged dataset."""
    root = Path(root).resolve()
    lines = [
        f"path: {root.as_posix()}",
        "train: images/train",
        "val: images/val",
        "test: images/test",
        "names:",
        *[f"  {i}: {name}" for i, name in enumerate(names)],
    ]
    path = root / "dataset.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
