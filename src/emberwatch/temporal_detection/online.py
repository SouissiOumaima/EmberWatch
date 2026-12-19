"""Online smoke detection, one frame at a time per camera (used by the inference worker).

For every new frame of a camera, `StreamingDetector.update`:

1. cuts the preprocessed frame (1040 x 1856) into its 45 tiles and embeds them with the
   encoder of the single-frame baseline;
2. scores the frame with M3 on the embeddings of the last T frames of that camera (first
   frame repeated at the start of a stream, as in training), given the real time between
   frames; without an M3 checkpoint it uses the baseline score (top tile);
3. runs the alert rule of that camera: the k-of-n rule (`KOfNAlertRule`, latched until n
   negatives) or, with `rule_config`, the calibrated rule with hysteresis of WP 1.7
   (`alert_rule.AlertRuleConfig`, its probabilities mapped back to raw scores).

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
from emberwatch.temporal_detection.alert_rule import AlertRuleConfig, HysteresisAlertRule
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


@dataclass
class _CameraState:
    rule: KOfNAlertRule | HysteresisAlertRule
    stack: deque = field(default_factory=deque)  # (seconds, N x D embedding tensor)


class StreamingDetector:
    """Encoder of the baseline + M3 head (optional) + alert rule, per camera.

    With `onnx_dir` the encoder and the head run in ONNX Runtime (graphs written by
    `emberwatch.temporal_detection.export_onnx`: `encoder.onnx`, `m3.onnx`, or the `_int8`
    versions with `onnx_int8=True`); the checkpoints still give the settings (tile size,
    number of frames). Without it they run in PyTorch.
    """

    def __init__(
        self,
        encoder_checkpoint: str | Path,
        m3_checkpoint: str | Path | None = None,
        threshold: float = 0.5,
        k: int = 2,
        n: int = 3,
        device: str | None = None,
        rule_config: AlertRuleConfig | None = None,
        onnx_dir: str | Path | None = None,
        onnx_int8: bool = False,
        threads: int = 0,
    ) -> None:
        import torch

        from emberwatch.temporal_detection.models.baseline import TileClassifier
        from emberwatch.temporal_detection.models.st_model import build_st_model

        self.torch = torch
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        saved = torch.load(encoder_checkpoint, map_location="cpu")
        settings = saved["settings"]
        self.tile_size, self.overlap = settings["tile_size"], settings["overlap"]
        self.onnx = None
        self.encoder = None
        if onnx_dir is None:
            self.encoder = TileClassifier(
                settings["backbone"], pretrained=False, pooling=settings["pooling"]
            )
            self.encoder.load_state_dict(saved["state_dict"])
            self.encoder.to(self.device).eval()

        self.head = None
        self.n_frames = 1
        self.model_version = f"baseline-{settings['backbone']}@0.1"
        m3_settings = None
        if m3_checkpoint is not None:
            saved = torch.load(m3_checkpoint, map_location="cpu")
            m3_settings = s = saved["settings"]
            if onnx_dir is None:
                self.head = build_st_model(
                    embedding_size=s["embedding_size"],
                    n_tiles=s["n_tiles"],
                    hidden=s["hidden"],
                    temporal=s["temporal"],
                    spatial=s["spatial"],
                    layers=s["layers"],
                    differences=s.get("differences", False),
                )
                self.head.load_state_dict(saved["state_dict"])
                self.head.to(self.device).eval()
            self.n_frames = int(s["n_frames"])
            from emberwatch.temporal_detection.models.st_model import model_version

            self.model_version = model_version(s)
        if onnx_dir is not None:
            self.onnx = _load_onnx(Path(onnx_dir), m3_settings is not None, onnx_int8, threads)
            name, version = self.model_version.rsplit("@", 1)
            self.model_version = f"{name}-onnx{'-int8' if onnx_int8 else ''}@{version}"
        self.rule_config = rule_config
        if rule_config is not None:  # calibrated rule: its raw "on" threshold drives the tiles
            rule = rule_config.build()
            threshold, k, n = rule.on_threshold, rule.k, rule.n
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
            rule = (
                self.rule_config.build()
                if self.rule_config is not None
                else KOfNAlertRule(self.k, self.n, self.threshold)
            )
            state = _CameraState(rule)
            self._cameras[camera_id] = state

        tiles, self.corners = tile_frame(frame, self.tile_size, self.overlap)
        if self.onnx is not None:
            score, tile_scores = self._score_onnx(state, tiles, timestamp)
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
                # differences in float64: a unix time (~1.6e9 s) in float32 is only exact to
                # 128 s, which would turn 60 s steps into 0 or 128 s
                seconds = np.array([s for s, _ in stack], dtype=np.float64)
                steps = np.clip(np.diff(seconds), 0, None).astype(np.float32)
                dt = torch.from_numpy(steps)[None].to(self.device)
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

    def _score_onnx(self, state: _CameraState, tiles: np.ndarray, timestamp: datetime):
        """Same computation as the PyTorch path, in ONNX Runtime (numpy embeddings)."""
        embedded, tile_logits = self.onnx.embed(tiles)
        state.stack.append((timestamp.timestamp(), embedded))
        while len(state.stack) > self.n_frames:
            state.stack.popleft()
        if self.onnx.m3 is None:
            frame_logit = float(tile_logits.max())
        else:
            stack = list(state.stack)
            stack = [stack[0]] * (self.n_frames - len(stack)) + stack  # repeat the first
            x = np.stack([e for _, e in stack])[None].astype(np.float32)  # 1 x T x N x D
            seconds = np.array([t for t, _ in stack], dtype=np.float64)
            dt = np.clip(np.diff(seconds), 0, None)[None].astype(np.float32)
            tile_logits, frame_logit = self.onnx.head(x, dt)
        return float(_sigmoid(frame_logit)), _sigmoid(tile_logits).astype(np.float32)


def _sigmoid(x):
    return 1 / (1 + np.exp(-np.asarray(x, dtype=np.float64)))


def _load_onnx(folder: Path, with_m3: bool, int8: bool, threads: int):
    """ONNX Runtime sessions of the exported encoder (and head); clear error if missing."""
    from emberwatch.temporal_detection.export_onnx import OnnxDetector

    suffix = "_int8" if int8 else ""
    encoder = folder / f"encoder{suffix}.onnx"
    m3 = folder / f"m3{suffix}.onnx" if with_m3 else None
    missing = [p for p in (encoder, m3) if p is not None and not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"{', '.join(map(str, missing))} not found: run "
            "python -m emberwatch.temporal_detection.export_onnx first"
        )
    return OnnxDetector(encoder, m3, threads)
