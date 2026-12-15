"""Original frame size of each FIgLib sequence.

The frames used for training and replay are already resized (1040 x 1856), so they no longer
tell whether a sequence was recorded at 3072 x 2048 (3:2) or 2048 x 1536 (4:3). `locate()`
needs boxes in the pixels of `cameras.json`, and an old 4:3 frame does not map onto a 3:2
camera image by stretching each axis (see `emberwatch.geolocation.rescale_box`). This module keeps
the original size per sequence in a small CSV, filled by
`scripts/temporal_detection/figlib_frame_sizes.py` from one frame header per sequence.
"""

from __future__ import annotations

import csv
import io
import tarfile
from pathlib import Path
from typing import BinaryIO

from PIL import Image

from emberwatch.temporal_detection.data.figlib import parse_frame_name

REPO_ROOT = Path(__file__).resolve().parents[3]
FRAME_SIZES_CSV = REPO_ROOT / "configs/temporal_detection/figlib_frame_sizes.csv"
FIELDS = ("sequence_id", "width", "height")
HEADER_BYTES = 256 * 1024  # JPEG header (SOF marker) is well inside, EXIF included


def load_frame_sizes(path: str | Path = FRAME_SIZES_CSV) -> dict[str, tuple[int, int]]:
    """`{sequence_id: (width, height)}` of the original frames; empty if the file is missing."""
    path = Path(path)
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {
            row["sequence_id"]: (int(row["width"]), int(row["height"])) for row in csv.DictReader(f)
        }


def write_frame_sizes(
    sizes: dict[str, tuple[int, int]], path: str | Path = FRAME_SIZES_CSV
) -> Path:
    """Write the table sorted by sequence id."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for sequence_id, (width, height) in sorted(sizes.items()):
            writer.writerow([sequence_id, width, height])
    return path


def jpeg_size(data: bytes) -> tuple[int, int]:
    """(width, height) from the first bytes of a JPEG; the image data itself is not needed."""
    with Image.open(io.BytesIO(data)) as image:
        return image.size


def size_from_archive(stream: BinaryIO) -> tuple[int, int] | None:
    """Size of the first frame of a FIgLib .tgz/.tar read as a stream.

    Only the archive up to that frame is read, so a whole sequence is not downloaded.
    """
    with tarfile.open(fileobj=stream, mode="r|*") as tar:
        for member in tar:
            name = Path(member.name).name
            if member.isfile() and parse_frame_name(name):
                source = tar.extractfile(member)
                if source is not None:
                    return jpeg_size(source.read(HEADER_BYTES))
    return None
