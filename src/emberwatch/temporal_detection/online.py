"""Online smoke detection, one frame at a time per camera (used by the inference worker).

For every new frame of a camera, `StreamingDetector.update`:

1. cuts the preprocessed frame (1040 x 1856) into its 45 tiles and embeds them with the
   encoder of the single-frame baseline;
2. scores the frame with M3 on the embeddings of the last T frames of that camera (first
   frame repeated at the start of a stream, as in training), given the real time between
   frames; without an M3 checkpoint it uses the baseline score (top tile);
3. runs the k-of-n alert rule of that camera (`KOfNAlertRule`, latched until n negatives).

Each frame is embedded once: the stack of the last T embeddings is kept per camera.
`tile_box` maps a tile back to a box in original image pixels for the alert.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from emberwatch.common.persistence import KOfNAlertRule
from emberwatch.temporal_detection.data.figlib import CROP_TOP, RESIZE, tile_frame


@dataclass
class FrameResult:
    camera_id: str
    timestamp: datetime
    score: float  # smoke probability of the frame
    tile_scores: np.ndarray  # one probability per tile
    alert: bool  # True only on the frame that raises an alert
    latency_ms: float  # tiling + encoder + M3 + rule
    stack_size: int  # real frames in the stack (before padding)


def tile_box(
    corner: tuple[int, int],
    tile_size: int,
    original_size: tuple[int, int],
    resize: tuple[int, int] = RESIZE,
    crop_top: int = CROP_TOP,
) -> list[float]:
    """Box [x1, y1, x2, y2] in original image pixels of the tile at `corner` (y, x).

    Inverts the preprocessing: resize to `resize` (height, width), then `crop_top` rows off.
    `original_size` is (height, width) of the camera image.
    """
    y, x = corner
    scale_y, scale_x = original_size[0] / resize[0], original_size[1] / resize[1]
    return [
        round(x * scale_x, 1),
        round((y + crop_top) * scale_y, 1),
        round((x + tile_size) * scale_x, 1),
        round((y + crop_top + tile_size) * scale_y, 1),
    ]


def frame_box_to_camera(
    box: list[float], frame_size: tuple[int, int], camera_size: tuple[int, int]
) -> list[float]:
    """Box in original frame pixels -> box in camera image pixels (cameras.json).

    Sizes are (width, height). The horizontal field of view of a camera is the same for every
    frame size it recorded, so the frame is scaled uniformly about its centre (the rule of
    `to_camera_pixels` in scripts/geolocation/known_fires.py). An old 2048 x 1536 frame thus
    reaches above and below a 3072 x 2048 camera image: stretching each axis separately would
    keep the bearing but shift the elevation of rows far from the centre.
    """
    (frame_w, frame_h), (camera_w, camera_h) = frame_size, camera_size
    if (frame_w, frame_h) == (camera_w, camera_h):
        return [float(v) for v in box]
    scale = camera_w / frame_w
    x1, y1, x2, y2 = box
    return [
        round(max(camera_w / 2 + (x1 - frame_w / 2) * scale, 0.0), 1),
        round(max(camera_h / 2 + (y1 - frame_h / 2) * scale, 0.0), 1),
        round(camera_w / 2 + (x2 - frame_w / 2) * scale, 1),
        round(camera_h / 2 + (y2 - frame_h / 2) * scale, 1),
    ]


@dataclass
class _CameraState:
    rule: KOfNAlertRule
    stack: deque = field(default_factory=deque)  # (seconds, N x D embedding tensor)


class StreamingDetector:
    """Encoder of the baseline + M3 head (optional) + alert rule, per camera."""

    def __init__(
        self,
        encoder_checkpoint: str | Path,
        m3_checkpoint: str | Path | None = None,
        threshold: float = 0.5,
        k: int = 2,
        n: int = 3,
        device: str | None = None,
    ) -> None:
        import torch

        from emberwatch.temporal_detection.models.baseline import TileClassifier
        from emberwatch.temporal_detection.models.st_model import build_st_model

        self.torch = torch
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        saved = torch.load(encoder_checkpoint, map_location="cpu")
        settings = saved["settings"]
        self.tile_size, self.overlap = settings["tile_size"], settings["overlap"]
        self.encoder = TileClassifier(
            settings["backbone"], pretrained=False, pooling=settings["pooling"]
        )
        self.encoder.load_state_dict(saved["state_dict"])
        self.encoder.to(self.device).eval()

        self.head = None
        self.n_frames = 1
        self.model_version = f"baseline-{settings['backbone']}@0.1"
        if m3_checkpoint is not None:
            saved = torch.load(m3_checkpoint, map_location="cpu")
            s = saved["settings"]
            self.head = build_st_model(
                embedding_size=s["embedding_size"],
                n_tiles=s["n_tiles"],
                hidden=s["hidden"],
                temporal=s["temporal"],
                spatial=s["spatial"],
                layers=s["layers"],
            )
            self.head.load_state_dict(saved["state_dict"])
            self.head.to(self.device).eval()
            self.n_frames = int(s["n_frames"])
            self.model_version = f"m3-{s['temporal']}-{s['spatial']}-t{self.n_frames}@0.1"
        self.threshold, self.k, self.n = threshold, k, n
        self.corners: list[tuple[int, int]] = []
        self._cameras: dict[str, _CameraState] = {}

    def reset(self, camera_id: str) -> None:
        """Forget the history of a camera (new stream)."""
        self._cameras.pop(camera_id, None)

    def update(self, camera_id: str, frame: np.ndarray, timestamp: datetime) -> FrameResult:
        """Score the newest preprocessed frame (H x W x 3, uint8) of `camera_id`."""
        torch = self.torch
        start = time.perf_counter()
        state = self._cameras.get(camera_id)
        if state is None:
            state = _CameraState(KOfNAlertRule(self.k, self.n, self.threshold))
            self._cameras[camera_id] = state

        tiles, self.corners = tile_frame(frame, self.tile_size, self.overlap)
        with torch.no_grad(), torch.autocast(self.device.type, enabled=self.device.type == "cuda"):
            embedded = self.encoder.embed(torch.from_numpy(tiles[None]).to(self.device))[0].float()
            state.stack.append((timestamp.timestamp(), embedded))
            while len(state.stack) > self.n_frames:
                state.stack.popleft()
            if self.head is None:
                tile_logits = self.encoder.head(embedded).squeeze(-1)
                frame_logit = tile_logits.max()
            else:
                stack = list(state.stack)
                stack = [stack[0]] * (self.n_frames - len(stack)) + stack  # repeat the first
                x = torch.stack([e for _, e in stack])[None].float()  # 1 x T x N x D
                seconds = torch.tensor([s for s, _ in stack], dtype=torch.float32)
                dt = (seconds[1:] - seconds[:-1]).clamp(min=0)[None].to(self.device)
                tile_logits, frame_logit = self.head(x, dt)
                tile_logits, frame_logit = tile_logits[0], frame_logit[0]
            score = float(torch.sigmoid(frame_logit.float()))
            tile_scores = torch.sigmoid(tile_logits.float()).cpu().numpy()
        alert = state.rule.update(score)
        return FrameResult(
            camera_id=camera_id,
            timestamp=timestamp,
            score=score,
            tile_scores=tile_scores,
            alert=alert,
            latency_ms=(time.perf_counter() - start) * 1000,
            stack_size=len(state.stack),
        )
