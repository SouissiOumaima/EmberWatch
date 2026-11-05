"""FIgLib sequence index, splits and frame-stack dataset.

Layout of a FIgLib download (one folder per sequence):

    <root>/<sequence id>/<unix timestamp>_<offset>.jpg
    e.g. 20160604_FIRE_rm-n-mobo-c/1465065308_-02400.jpg

Sequence ids start with the date and end with the camera, with "_" or "-" in between:
    20160604_FIRE_rm-n-mobo-c, 20200906-BobcatFire-wilson-e-mobo-c,
    20230718.131911-FIRE-bh-w-mobo-c, 20250123_GilmanFire_tdllns-mobo-c.
Cameras ending in "-m" are the monochrome version of the "-c" (colour) camera.

The offset is in seconds relative to the first frame where smoke is visible:
negative before, zero on that frame, positive after. A frame is labelled smoke
when its offset is >= 0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

SPLIT_COLUMNS = ("sequence_id", "fire_id", "camera_id", "split")
INDEX_COLUMNS = (
    "sequence_id",
    "fire_id",
    "camera_id",
    "path",
    "timestamp",
    "offset_s",
    "label",
)
SPLITS = ("train", "val", "test")

_FRAME_NAME = re.compile(r"^(?P<ts>\d+)_(?P<offset>[+-]?\d+)\.jpe?g$", re.IGNORECASE)
_SEQUENCE_DATE = re.compile(r"^(?P<date>\d{8})")
# site, optional direction or sub-camera ("n", "tcs3"), model, optional colour/mono flag
_SEQUENCE_CAMERA = re.compile(
    r"(?:^|[_-])(?P<camera>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?-(?:mobo|iqeye)(?:-[a-z])?)$"
)


@dataclass(frozen=True)
class FrameRecord:
    """One frame of a FIgLib sequence."""

    sequence_id: str
    path: Path
    timestamp: datetime
    offset_s: int  # seconds relative to the first frame with visible smoke

    @property
    def is_smoke(self) -> bool:
        return self.offset_s >= 0


def parse_sequence_name(name: str) -> tuple[str, str]:
    """Split a sequence folder name into (fire_id, camera_id).

    "20160604_FIRE_rm-n-mobo-c"            -> ("20160604_FIRE", "rm-n-mobo-c")
    "20200906-BobcatFire-wilson-e-mobo-c"  -> ("20200906-BobcatFire", "wilson-e-mobo-c")
    """
    camera = _SEQUENCE_CAMERA.search(name)
    if _SEQUENCE_DATE.match(name) is None or camera is None:
        raise ValueError(f"not a FIgLib sequence folder name: {name!r}")
    fire_id = name[: camera.start("camera")].rstrip("_-")
    if not fire_id:
        raise ValueError(f"not a FIgLib sequence folder name: {name!r}")
    return fire_id, camera["camera"]


def sequence_date(name: str) -> str:
    """Date (YYYYMMDD) of a sequence, used to group sequences of the same fire."""
    match = _SEQUENCE_DATE.match(name)
    if match is None:
        raise ValueError(f"not a FIgLib sequence folder name: {name!r}")
    return match["date"]


def sequence_flags(name: str) -> dict[str, bool]:
    """Sequences the SmokeyNet paper left out: monochrome cameras and night-time fires."""
    _, camera = parse_sequence_name(name)
    return {"monochrome": camera.endswith("-m"), "night": "night" in name.lower()}


def parse_frame_name(name: str) -> tuple[datetime, int] | None:
    """Return (UTC timestamp, offset in seconds) for a frame file name, None otherwise."""
    match = _FRAME_NAME.match(name)
    if match is None:
        return None
    timestamp = datetime.fromtimestamp(int(match["ts"]), tz=UTC)
    return timestamp, int(match["offset"])


def index_sequences(root: str | Path, exclude: set[str] | None = None) -> pd.DataFrame:
    """Scan a FIgLib download and return one row per frame with its ignition offset.

    Folders that are not sequences and files that are not frames (videos, label files)
    are skipped. `exclude` lists sequence ids to leave out (night, black-and-white...).
    """
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"FIgLib root not found: {root}")
    exclude = exclude or set()

    rows = []
    for seq_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if seq_dir.name in exclude:
            continue
        try:
            fire_id, camera_id = parse_sequence_name(seq_dir.name)
        except ValueError:
            continue
        for frame_path in seq_dir.iterdir():
            parsed = parse_frame_name(frame_path.name)
            if parsed is None:
                continue
            timestamp, offset_s = parsed
            rows.append(
                {
                    "sequence_id": seq_dir.name,
                    "fire_id": fire_id,
                    "camera_id": camera_id,
                    "path": frame_path,
                    "timestamp": timestamp,
                    "offset_s": offset_s,
                    "label": int(offset_s >= 0),
                }
            )

    index = pd.DataFrame(rows, columns=list(INDEX_COLUMNS))
    return index.sort_values(["sequence_id", "timestamp"], ignore_index=True)


def make_splits(
    index: pd.DataFrame, val_frac: float = 0.15, test_frac: float = 0.15, seed: int = 0
) -> pd.DataFrame:
    """Split sequences by fire event (I1 format: sequence_id, fire_id, camera_id, split).

    Sequences are grouped by date, and a whole group goes to one split. FIgLib names the
    same fire in several ways (other cameras, "-c" and "-m" versions, "Jimfire-0921" and
    "Jimfire-1101"), so grouping by date is the safe way to keep a fire out of two splits.
    """
    if not (0 <= val_frac < 1 and 0 <= test_frac < 1 and val_frac + test_frac < 1):
        raise ValueError("val_frac and test_frac must be in [0, 1) and sum to less than 1")

    sequences = (
        index[["sequence_id", "fire_id", "camera_id"]]
        .drop_duplicates()
        .sort_values("sequence_id", ignore_index=True)
    )
    dates = sequences["sequence_id"].map(sequence_date)
    groups = np.array(sorted(dates.unique()))
    rng = np.random.default_rng(seed)
    rng.shuffle(groups)

    n_test = round(len(groups) * test_frac)
    n_val = round(len(groups) * val_frac)
    split_of_group = {group: "test" for group in groups[:n_test]}
    split_of_group |= {group: "val" for group in groups[n_test : n_test + n_val]}
    split_of_group |= {group: "train" for group in groups[n_test + n_val :]}

    sequences["split"] = dates.map(split_of_group)
    return sequences[list(SPLIT_COLUMNS)]


def leakage_report(splits: pd.DataFrame) -> dict[str, object]:
    """Check that no fire and no date appears in two splits; return counts per split.

    The report is the "rapport de non-fuite" required by the specification (M1).
    """
    dates = splits["sequence_id"].map(sequence_date)

    def leaking(keys: pd.Series) -> list[str]:
        per_key = splits.groupby(keys)["split"].nunique()
        return sorted(per_key[per_key > 1].index)

    leaking_fires, leaking_dates = leaking(splits["fire_id"]), leaking(dates)
    return {
        "ok": not leaking_fires and not leaking_dates,
        "leaking_fires": leaking_fires,
        "leaking_dates": leaking_dates,
        "fires": splits.groupby("split")["fire_id"].nunique().to_dict(),
        "sequences": splits["split"].value_counts().to_dict(),
        "cameras": splits.groupby("split")["camera_id"].nunique().to_dict(),
    }


def load_splits(path: str | Path) -> pd.DataFrame:
    """Read an I1 splits file and check its columns."""
    df = pd.read_csv(path)
    missing = set(SPLIT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"missing columns in {path}: {sorted(missing)}")
    return df


RESIZE = (1392, 1856)  # (height, width), as in SmokeyNet
CROP_TOP = 352  # rows of sky removed after the resize -> 1040 x 1856 frames


def _cv2():
    try:
        import cv2
    except ModuleNotFoundError as error:  # heavy dependency, only needed for images
        raise ModuleNotFoundError(
            "OpenCV is required: pip install -r requirements/temporal_detection.txt"
        ) from error
    return cv2


def preprocess_frame(
    frame: np.ndarray, resize: tuple[int, int] = RESIZE, crop_top: int = CROP_TOP
) -> np.ndarray:
    """Resize a H x W x C frame to `resize` (height, width), then remove `crop_top` sky rows.

    Frames already at the output size are returned unchanged, so raw and preprocessed
    folders can be read the same way.
    """
    if frame.ndim != 3:
        raise ValueError(f"expected a H x W x C frame, got shape {frame.shape}")
    height, width = resize
    if not 0 <= crop_top < height:
        raise ValueError("crop_top must be in [0, height)")
    if frame.shape[:2] == (height - crop_top, width):
        return frame
    cv2 = _cv2()
    resized = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    return resized[crop_top:]


def decode_frame(data: bytes) -> np.ndarray:
    """Decode JPEG bytes into an RGB H x W x 3 array."""
    cv2 = _cv2()
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("not a readable image")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def encode_frame(frame: np.ndarray, quality: int = 90) -> bytes:
    """Encode an RGB frame as JPEG bytes."""
    cv2 = _cv2()
    ok, buffer = cv2.imencode(
        ".jpg", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality]
    )
    if not ok:
        raise ValueError("JPEG encoding failed")
    return buffer.tobytes()


def load_frame(
    path: str | Path, resize: tuple[int, int] = RESIZE, crop_top: int = CROP_TOP
) -> np.ndarray:
    """Read a frame file (raw or already preprocessed) as a preprocessed RGB array."""
    # np.fromfile + imdecode also works with non-ASCII Windows paths, unlike cv2.imread
    return preprocess_frame(
        decode_frame(np.fromfile(path, dtype=np.uint8).tobytes()), resize, crop_top
    )


def preprocess_jpeg(
    data: bytes, resize: tuple[int, int] = RESIZE, crop_top: int = CROP_TOP, quality: int = 90
) -> bytes:
    """Raw JPEG bytes -> preprocessed JPEG bytes (used while downloading)."""
    return encode_frame(preprocess_frame(decode_frame(data), resize, crop_top), quality)


def _tile_starts(length: int, tile_size: int, stride: int) -> list[int]:
    starts = list(range(0, length - tile_size + 1, stride))
    if starts[-1] + tile_size < length:
        starts.append(length - tile_size)  # last tile flush with the border
    return starts


def tile_frame(
    frame: np.ndarray, tile_size: int = 224, overlap: int = 20
) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """Cut a H x W x C frame into overlapping tiles; returns tiles and their top-left corners.

    Tiles cover the whole frame. With the SmokeyNet settings (1040 x 1856 after resize and
    crop, 224 px tiles, 20 px overlap) this gives 5 x 9 = 45 tiles.
    """
    if frame.ndim != 3:
        raise ValueError(f"expected a H x W x C frame, got shape {frame.shape}")
    if not 0 <= overlap < tile_size:
        raise ValueError("overlap must be in [0, tile_size)")
    height, width = frame.shape[:2]
    if height < tile_size or width < tile_size:
        raise ValueError(f"frame {height}x{width} is smaller than one tile ({tile_size})")

    stride = tile_size - overlap
    corners = [
        (y, x)
        for y in _tile_starts(height, tile_size, stride)
        for x in _tile_starts(width, tile_size, stride)
    ]
    tiles = np.stack([frame[y : y + tile_size, x : x + tile_size] for y, x in corners])
    return tiles, corners


class FrameStackDataset:
    """Rolling stacks of the last N frames of each sequence, tiled, with labels."""

    def __init__(self, index: pd.DataFrame, n_frames: int = 3, tile_size: int = 224) -> None:
        self.index = index
        self.n_frames = n_frames
        self.tile_size = tile_size

    def __len__(self) -> int:
        raise NotImplementedError

    def __getitem__(self, i: int) -> tuple[np.ndarray, np.ndarray, int]:
        """Return (tiles T x N x C x H x W, tile labels, image label)."""
        raise NotImplementedError
