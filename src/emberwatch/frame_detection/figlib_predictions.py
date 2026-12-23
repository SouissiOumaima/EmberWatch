"""Per-frame YOLO + SAHI detections on the FIgLib evaluation splits (work package 2.4).

M2 is trained on D-Fire only; FIgLib is read here for evaluation, through the I1 split file
and the frame naming helpers of `temporal_detection.data.figlib` (offsets and labels are
then exactly the ones M3 uses). Detections are cached in one CSV per split, one row per
frame, so that the persistence rule and the metrics are computed without the GPU.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from emberwatch.frame_detection.sahi_inference import Detection, frame_score
from emberwatch.temporal_detection.data.figlib import index_sequences, load_splits

DETECTION_COLUMNS = (
    "sequence_id",
    "fire_id",
    "camera_id",
    "frame",
    "timestamp",
    "offset_s",
    "label",
    "n_boxes",
    "score",
    "boxes",
)


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_frames(
    root: str | Path, splits_csv: str | Path, split: str
) -> tuple[pd.DataFrame, list[str]]:
    """Frames on disk of the sequences of one I1 split, and the split sequences missing on disk."""
    splits = load_splits(splits_csv)
    wanted = set(splits.loc[splits["split"] == split, "sequence_id"])
    if not wanted:
        raise ValueError(f"no sequence in split {split!r}")
    index = index_sequences(root)
    frames = index[index["sequence_id"].isin(wanted)].reset_index(drop=True)
    missing = sorted(wanted - set(frames["sequence_id"]))
    return frames, missing


def _done_frames(out_csv: Path) -> set[tuple[str, str]]:
    if not out_csv.exists():
        return set()
    done = pd.read_csv(out_csv, usecols=["sequence_id", "frame"])
    return set(zip(done["sequence_id"], done["frame"], strict=True))


def _row(frame: pd.Series, detections: list[Detection]) -> dict:
    boxes = [
        [round(b.x1, 1), round(b.y1, 1), round(b.x2, 1), round(b.y2, 1), round(s, 4)]
        for b, s in detections
    ]
    return {
        "sequence_id": frame["sequence_id"],
        "fire_id": frame["fire_id"],
        "camera_id": frame["camera_id"],
        "frame": Path(frame["path"]).name,
        "timestamp": pd.Timestamp(frame["timestamp"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "offset_s": int(frame["offset_s"]),
        "label": int(frame["label"]),
        "n_boxes": len(detections),
        "score": round(frame_score(detections), 4),
        "boxes": json.dumps(boxes),
    }


def check_run_metadata(meta_path: Path, meta: dict) -> None:
    """Write the run settings next to the cache, or fail if a resumed run used other ones."""
    if meta_path.exists():
        previous = json.loads(meta_path.read_text(encoding="utf-8"))
        changed = {k for k in meta if previous.get(k) != meta[k]}
        if changed:
            raise ValueError(
                f"{meta_path} was written with other settings ({', '.join(sorted(changed))}); "
                "delete the cache or use another --out"
            )
        return
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def detect_frames(
    frames: pd.DataFrame,
    detect: Callable[[Path], list[Detection]],
    out_csv: str | Path,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Run `detect` on every frame not yet in `out_csv`; append one row per frame.

    Rows are written after each sequence, so an interrupted run resumes where it stopped.
    Returns the number of frames processed in this call.
    """
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    done = _done_frames(out_csv)
    todo = frames[
        [
            (s, Path(p).name) not in done
            for s, p in zip(frames["sequence_id"], frames["path"], strict=True)
        ]
    ]
    processed = 0
    for _, group in todo.groupby("sequence_id", sort=True):
        rows = []
        for _, frame in group.sort_values("timestamp").iterrows():
            rows.append(_row(frame, detect(Path(frame["path"]))))
            processed += 1
            if progress:
                progress(processed, len(todo))
        pd.DataFrame(rows, columns=list(DETECTION_COLUMNS)).to_csv(
            out_csv, mode="a", header=not out_csv.exists(), index=False
        )
    return processed


def load_detections(path: str | Path) -> pd.DataFrame:
    """Read a detection cache, sorted by sequence and time."""
    detections = pd.read_csv(path)
    missing = set(DETECTION_COLUMNS) - set(detections.columns)
    if missing:
        raise ValueError(f"{path} lacks columns {sorted(missing)}")
    return detections.sort_values(["sequence_id", "timestamp"], ignore_index=True)
