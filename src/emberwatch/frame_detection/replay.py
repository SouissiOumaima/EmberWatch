"""Frame-by-frame replay of a FIgLib sequence through M2, for the defence demo (lot 2.4).

Each frame goes, in time order, through a detector (YOLO + SAHI live, or the cached
detections of the same run) and the shared k-of-n rule (`KOfNAlertRule`), exactly as an
online system would: the decision at frame t only uses frames up to t. The step that raises
the rule becomes an `Alert` (contract I3), ready to be handed to the backend.

Nothing here touches the backend: `scripts/frame_detection/demo_replay.py` serves the API
and calls `publish_alert` with the alert built here.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from emberwatch.common.contracts import Alert, Box, CameraMeta, Location
from emberwatch.common.persistence import KOfNAlertRule
from emberwatch.frame_detection.sahi_inference import Detection, frame_score
from emberwatch.geolocation.rescale import rescale_box
from emberwatch.temporal_detection.data.figlib import CROP_TOP, RESIZE

DEMO_MODEL_VERSION = "yolo-smoke-sahi-k2of5@0.1"


@dataclass(frozen=True)
class ReplayStep:
    """What the online system knows after frame `index` of the replay."""

    index: int
    frame: pd.Series
    score: float
    best_box: Box | None
    hits: int
    fired: bool


def sequence_frames(
    index: pd.DataFrame, sequence_id: str, start_offset: int | None
) -> pd.DataFrame:
    """Frames of one sequence in time order, from `start_offset` seconds (None: from the start)."""
    frames = index[index["sequence_id"] == sequence_id]
    if frames.empty:
        raise ValueError(f"sequence not on disk: {sequence_id}")
    if start_offset is not None:
        frames = frames[frames["offset_s"] >= start_offset]
    return frames.sort_values("timestamp", ignore_index=True)


def to_original_pixels(
    box: Box,
    width: int,
    height: int,
    resize: tuple[int, int] = RESIZE,
    crop_top: int = CROP_TOP,
) -> Box:
    """Map a box of the preprocessed frame (resize, then sky crop) back to original pixels.

    `width` x `height` must be the original size of the frames of the sequence: the resize of
    the preprocessing did not keep their proportions, so it is undone axis by axis.
    """
    resized_h, resized_w = resize
    sx, sy = width / resized_w, height / resized_h
    return Box(
        x1=box.x1 * sx,
        y1=(box.y1 + crop_top) * sy,
        x2=box.x2 * sx,
        y2=(box.y2 + crop_top) * sy,
    )


def to_camera_pixels(
    box: Box, camera: CameraMeta, frame_size: tuple[int, int] | None = None
) -> Box:
    """Box of the preprocessed frame in the pixels of the camera image (I5), for `locate()`.

    `frame_size` is the (width, height) of the original frames of the sequence
    (`configs/temporal_detection/figlib_frame_sizes.csv`). The resize is first undone axis by
    axis back to that size, then `rescale_box` (I2) applies one uniform scale onto the camera
    image, as the worker does: an old 4:3 frame must not be stretched onto a 3:2 camera image,
    which would bias the elevation and the DEM distance. Without `frame_size` the sequence is
    assumed to be recorded at the camera size.
    """
    original = frame_size or (camera.image_width, camera.image_height)
    return rescale_box(to_original_pixels(box, *original), original, camera)


def cached_detector(detections_csv: str | Path) -> Callable[[Path], list[Detection]]:
    """Detector that returns the cached boxes of `predict_figlib.py` for a frame path."""
    cache = pd.read_csv(detections_csv, usecols=["sequence_id", "frame", "boxes"])
    by_frame = {(row.sequence_id, row.frame): json.loads(row.boxes) for row in cache.itertuples()}

    def detect(path: Path) -> list[Detection]:
        key = (Path(path).parent.name, Path(path).name)
        if key not in by_frame:
            raise KeyError(f"frame not in the detection cache: {key[0]}/{key[1]}")
        return [
            (Box(x1=x1, y1=y1, x2=x2, y2=y2), float(score))
            for x1, y1, x2, y2, score in by_frame[key]
        ]

    return detect


def replay(
    frames: pd.DataFrame,
    detect: Callable[[Path], list[Detection]],
    rule: KOfNAlertRule,
) -> Iterator[ReplayStep]:
    """Feed the frames one at a time to `detect` and `rule`; yield what is known after each."""
    window: list[bool] = []
    for i, frame in frames.iterrows():
        detections = detect(Path(frame["path"]))
        score = frame_score(detections)
        best_box = detections[0][0] if detections else None
        fired = rule.update(score)
        window = (window + [score >= rule.threshold])[-rule.n :]
        yield ReplayStep(int(i), frame, score, best_box, sum(window), fired)


def build_alert(
    step: ReplayStep,
    evidence: list[str],
    camera: CameraMeta | None,
    model_version: str = DEMO_MODEL_VERSION,
    locate: Callable[[Box, CameraMeta], Location] | None = None,
    frame_size: tuple[int, int] | None = None,
) -> Alert:
    """Alert (I3) raised at `step`: best box in original pixels, evidence frames oldest first.

    The box is put in the pixels of the camera image (I5) by `to_camera_pixels`, from the
    original frame size of the sequence (`frame_size`, width x height); without camera metadata
    the alert cannot be built, because the contract requires original-frame pixels.
    """
    if step.best_box is None:
        raise ValueError("an alert needs a box: the rule fired on a frame without detection")
    if camera is None:
        raise ValueError(f"camera not in the I5 file: {step.frame['camera_id']}")
    box = to_camera_pixels(step.best_box, camera, frame_size)
    models: dict[str, Any] = {"M2": model_version}
    location = None
    if locate is not None:
        location = locate(box, camera)
        models["M5"] = "locate (I2)"
    return Alert(
        camera_id=str(step.frame["camera_id"]),
        sequence_id=str(step.frame["sequence_id"]),
        t_first_detection=pd.Timestamp(step.frame["timestamp"]).to_pydatetime(),
        confidence=round(step.score, 4),
        box=[round(v, 1) for v in box.to_list()],
        evidence_frames=evidence,
        location=location,
        models=models,
    )
