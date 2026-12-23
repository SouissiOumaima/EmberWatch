"""Work package 1.9: export the detector to ONNX, quantize it to INT8, check and time it.

Two graphs are exported, as the replay worker runs them:

- `encoder.onnx`: the tile CNN of the baseline. Input `tiles` N x 224 x 224 x 3 uint8 (the
  45 tiles of one frame, N dynamic); outputs `embeddings` N x 512 and `tile_logits` N.
  Normalisation is inside the graph, so the caller only tiles the frame.
- `m3.onnx`: the M3 head. Inputs `embeddings` 1 x T x 45 x 512 (oldest frame first) and
  `dt_s` 1 x (T - 1) seconds between frames; outputs `tile_logits` 45 and `frame_logit`.

INT8:

- the encoder is quantized statically (QDQ, per-channel weights, activations calibrated on
  tiles of real frames given with `--calibration-frames`). Without frames it falls back to
  dynamic quantization of the linear layers only (dynamic INT8 convolutions, ConvInteger,
  are several times slower than FP32 on CPU), and the report says so;
- the M3 head is quantized dynamically (its MatMul / LSTM weights). It is small, so the mix
  INT8 encoder + FP32 head is checked as well (`onnx_int8_encoder_fp32_m3`).

Every exported graph is checked against PyTorch on the same inputs (largest difference of
the probabilities) and timed per frame on the CPU (45 tiles + head), next to PyTorch.
With `--eval-frames` and `--splits`, frame scores of PyTorch, ONNX FP32 and ONNX INT8 are
also compared on labelled frames (AUC, decision agreement at `--threshold`).

Example:
    python -m emberwatch.temporal_detection.export_onnx \\
        --encoder models/baseline_best.pt --m3 models/m3_t5_best.pt \\
        --calibration-frames data/interim/figlib_1040x1856 --out models/onnx
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

OPSET = 17


# --------------------------------------------------------------------------- loading


def load_encoder(path: str | Path):
    import torch

    from emberwatch.temporal_detection.models.baseline import TileClassifier

    saved = torch.load(path, map_location="cpu")
    s = saved["settings"]
    model = TileClassifier(s["backbone"], pretrained=False, pooling=s["pooling"])
    model.load_state_dict(saved["state_dict"])
    return model.eval(), s


def load_m3(path: str | Path):
    import torch

    from emberwatch.temporal_detection.models.st_model import build_st_model

    saved = torch.load(path, map_location="cpu")
    s = saved["settings"]
    model = build_st_model(
        embedding_size=s["embedding_size"],
        n_tiles=s["n_tiles"],
        hidden=s["hidden"],
        temporal=s["temporal"],
        spatial=s["spatial"],
        layers=s["layers"],
        differences=s.get("differences", False),
    )
    model.load_state_dict(saved["state_dict"])
    return model.eval(), s


# --------------------------------------------------------------------------- export


def _encoder_wrapper(model):
    import torch

    class Encoder(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.model = model

        def forward(self, tiles):  # N x H x W x C uint8
            embeddings = self.model.embed(tiles[None])[0]
            return embeddings, self.model.head(embeddings).squeeze(-1)

    return Encoder().eval()


def _m3_wrapper(model):
    import torch

    class Head(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.model = model

        def forward(self, embeddings, dt_s):
            tile_logits, frame_logits = self.model(embeddings, dt_s)
            return tile_logits[0], frame_logits[0]

    return Head().eval()


def export_encoder(model, path: Path, tile_size: int = 224) -> Path:
    import torch

    tiles = torch.randint(0, 256, (45, tile_size, tile_size, 3), dtype=torch.uint8)
    torch.onnx.export(
        _encoder_wrapper(model),
        (tiles,),
        str(path),
        input_names=["tiles"],
        output_names=["embeddings", "tile_logits"],
        dynamic_axes={"tiles": {0: "n"}, "embeddings": {0: "n"}, "tile_logits": {0: "n"}},
        opset_version=OPSET,
        dynamo=False,
    )
    return path


def export_m3(model, n_frames: int, n_tiles: int, embedding_size: int, path: Path) -> Path:
    import torch

    embeddings = torch.randn(1, n_frames, n_tiles, embedding_size)
    dt_s = torch.full((1, max(n_frames - 1, 1)), 60.0)[:, : n_frames - 1]
    torch.onnx.export(
        _m3_wrapper(model),
        (embeddings, dt_s),
        str(path),
        input_names=["embeddings", "dt_s"],
        output_names=["tile_logits", "frame_logit"],
        opset_version=OPSET,
        dynamo=False,
    )
    return path


# --------------------------------------------------------------------------- INT8


class TileCalibrationReader:
    """Feeds the encoder with the tiles of real frames, one frame per batch.

    `set_range` lets ONNX Runtime calibrate frame by frame (`CalibStridedMinMax`): the
    histogram calibrators otherwise keep every activation of every frame in memory (about
    1.2 GB per frame of 45 tiles for a ResNet-34).
    """

    def __init__(self, frames: list[np.ndarray], tile_size: int, overlap: int) -> None:
        self.frames, self.tile_size, self.overlap = frames, tile_size, overlap
        self.set_range(0, len(frames))

    def __len__(self) -> int:
        return len(self.frames)

    def set_range(self, start_index: int, end_index: int) -> None:
        self._next, self._end = start_index, end_index

    def get_next(self):
        from emberwatch.temporal_detection.data.figlib import tile_frame

        if self._next >= self._end:
            return None
        frame = self.frames[self._next]
        self._next += 1
        return {"tiles": tile_frame(frame, self.tile_size, self.overlap)[0]}


def calibration_frames(root: Path, count: int, seed: int = 0) -> list[np.ndarray]:
    """`count` frames spread over the sequences under `root` (preprocessed 1040 x 1856)."""
    from emberwatch.temporal_detection.data.figlib import load_frame

    paths = sorted(p for p in root.rglob("*.jpg"))
    if not paths:
        raise FileNotFoundError(f"no .jpg frame under {root}")
    rng = np.random.default_rng(seed)
    chosen = rng.choice(len(paths), size=min(count, len(paths)), replace=False)
    return [load_frame(paths[i]) for i in sorted(chosen)]


CALIBRATION_METHODS = ("minmax", "percentile", "entropy")


def quantize_encoder(
    fp32: Path,
    out: Path,
    frames: list[np.ndarray] | None,
    settings,
    method: str = "percentile",
    percentile: float = 99.999,
) -> str:
    """Static QDQ INT8 with calibration frames, else dynamic. Returns the method used.

    `percentile` calibration ignores the rare extreme activations that make MinMax ranges
    too wide (and the INT8 steps too coarse); `entropy` minimises the KL divergence.
    """
    from onnxruntime.quantization import (
        CalibrationMethod,
        QuantFormat,
        QuantType,
        quantize_dynamic,
        quantize_static,
    )
    from onnxruntime.quantization.shape_inference import quant_pre_process

    prepared = out.with_name(out.stem + "_prep.onnx")
    quant_pre_process(str(fp32), str(prepared), skip_symbolic_shape=True)
    if frames:
        calibrate = {
            "minmax": CalibrationMethod.MinMax,
            "percentile": CalibrationMethod.Percentile,
            "entropy": CalibrationMethod.Entropy,
        }[method]
        extra = {"CalibStridedMinMax": 1}  # one frame at a time, whatever the method
        if method == "percentile":
            extra["CalibPercentile"] = percentile
        quantize_static(
            str(prepared),
            str(out),
            TileCalibrationReader(frames, settings["tile_size"], settings["overlap"]),
            quant_format=QuantFormat.QDQ,
            per_channel=True,
            activation_type=QuantType.QUInt8,
            weight_type=QuantType.QInt8,
            calibrate_method=calibrate,
            extra_options=extra,
        )
        label = f"{method} {percentile:g}" if method == "percentile" else method
        method = f"static QDQ, per-channel, {label}, {len(frames)} calibration frames"
    else:
        quantize_dynamic(
            str(prepared), str(out), weight_type=QuantType.QInt8,
            op_types_to_quantize=["MatMul", "Gemm"],
        )  # fmt: skip
        method = "dynamic (no calibration frames: only the linear layers are INT8)"
    prepared.unlink(missing_ok=True)
    return method


def quantize_m3(fp32: Path, out: Path) -> str:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    quantize_dynamic(str(fp32), str(out), weight_type=QuantType.QInt8)
    return "dynamic"


# --------------------------------------------------------------------------- runtime


class OnnxDetector:
    """ONNX Runtime twin of the encoder (+ M3 head): same inputs and outputs as PyTorch."""

    def __init__(self, encoder: str | Path, m3: str | Path | None = None, threads: int = 0):
        """`threads` 0 uses every logical core (ONNX Runtime's own default can use one)."""
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads or os.cpu_count() or 1
        providers = ["CPUExecutionProvider"]
        self.encoder = ort.InferenceSession(str(encoder), options, providers=providers)
        self.m3 = ort.InferenceSession(str(m3), options, providers=providers) if m3 else None

    def embed(self, tiles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """N x H x W x C uint8 -> embeddings N x D and tile logits N."""
        embeddings, tile_logits = self.encoder.run(None, {"tiles": tiles})
        return embeddings, tile_logits

    def head(self, stack: np.ndarray, dt_s: np.ndarray) -> tuple[np.ndarray, float]:
        """1 x T x N x D embeddings and 1 x (T - 1) seconds -> tile logits N, frame logit."""
        inputs = {"embeddings": stack.astype(np.float32)}
        if any(i.name == "dt_s" for i in self.m3.get_inputs()):
            inputs["dt_s"] = dt_s.astype(np.float32)
        tile_logits, frame_logit = self.m3.run(None, inputs)
        return tile_logits, float(frame_logit)


def _sigmoid(x):
    return 1 / (1 + np.exp(-np.asarray(x, dtype=np.float64)))


def file_mb(path: Path) -> float:
    return round(path.stat().st_size / 2**20, 2)


def torch_frame_scores(encoder, m3, tiles_seq, dt_s):
    """Frame probability of the last frame of `tiles_seq` (list of N x H x W x C) with PyTorch."""
    import torch

    with torch.no_grad():
        emb = [encoder.embed(torch.from_numpy(t[None]))[0] for t in tiles_seq]
        if m3 is None:
            logits = encoder.head(emb[-1]).squeeze(-1)
            return float(torch.sigmoid(logits.max())), torch.sigmoid(logits).numpy()
        tile_logits, frame_logit = m3(torch.stack(emb)[None], torch.from_numpy(dt_s))
        return float(torch.sigmoid(frame_logit[0])), torch.sigmoid(tile_logits[0]).numpy()


def onnx_frame_scores(detector: OnnxDetector, tiles_seq, dt_s):
    emb = [detector.embed(t)[0] for t in tiles_seq]
    if detector.m3 is None:
        logits = detector.embed(tiles_seq[-1])[1]
        return float(_sigmoid(logits.max())), _sigmoid(logits)
    tile_logits, frame_logit = detector.head(np.stack(emb)[None], dt_s)
    return float(_sigmoid(frame_logit)), _sigmoid(tile_logits)


def parity(encoder, m3, detector: OnnxDetector, inputs) -> dict[str, float]:
    """Largest absolute difference of frame and tile probabilities, PyTorch vs ONNX."""
    frame_diff, tile_diff = 0.0, 0.0
    for tiles_seq, dt_s in inputs:
        p_torch, t_torch = torch_frame_scores(encoder, m3, tiles_seq, dt_s)
        p_onnx, t_onnx = onnx_frame_scores(detector, tiles_seq, dt_s)
        frame_diff = max(frame_diff, abs(p_torch - p_onnx))
        tile_diff = max(tile_diff, float(np.abs(t_torch - t_onnx).max()))
    return {"max_frame_prob_diff": round(frame_diff, 5), "max_tile_prob_diff": round(tile_diff, 5)}


def time_per_frame(fn, repeats: int = 10, warmup: int = 2) -> dict[str, float]:
    """Milliseconds per call of `fn` (one frame: 45 tiles through the encoder, then M3)."""
    for _ in range(warmup):
        fn()
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    return {"mean_ms": round(float(np.mean(times)), 1), "p50_ms": round(float(np.median(times)), 1)}


def benchmark(encoder, m3, detectors: dict[str, OnnxDetector], tiles, n_frames, repeats):
    """Per-frame latency as in the worker: one new frame embedded, then the M3 head."""
    import torch

    emb_dim = encoder.embedding_size
    stack = np.zeros((1, n_frames, tiles.shape[0], emb_dim), dtype=np.float32)
    dt = np.full((1, n_frames - 1), 60.0, dtype=np.float32)

    def torch_step():
        with torch.no_grad():
            e = encoder.embed(torch.from_numpy(tiles[None]))
            if m3 is not None:
                x = torch.from_numpy(stack)
                x[0, -1] = e[0]
                m3(x, torch.from_numpy(dt))

    results = {"pytorch_fp32": time_per_frame(torch_step, repeats)}
    for name, det in detectors.items():

        def step(det=det):
            e, _ = det.embed(tiles)
            if det.m3 is not None:
                s = stack.copy()
                s[0, -1] = e
                det.head(s, dt)

        results[name] = time_per_frame(step, repeats)
    return results


def evaluate_on_frames(encoder, m3, detectors, frames_root, splits, split, count, threshold, s):
    """Frame scores of PyTorch and each ONNX graph on labelled frames of `split`.

    `count` frames are drawn at random; each frame is scored with its own last T frames, and
    every frame is embedded once per backend (cache), as in the worker.
    """
    import torch

    from emberwatch.temporal_detection.data.figlib import load_frame, tile_frame
    from emberwatch.temporal_detection.data.sequences import frame_table
    from emberwatch.temporal_detection.evaluate import frame_metrics

    table = frame_table(frames_root, splits=splits)
    table = table[table["split"] == split].sort_values(["sequence_id", "timestamp"])
    n_frames = 1 if m3 is None else int(s["n_frames"])
    rng = np.random.default_rng(0)
    picks = rng.choice(len(table), size=min(count, len(table)), replace=False)
    backends = ["pytorch_fp32", *detectors]
    cache: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]] = {b: {} for b in backends}

    def embedded(backend: str, path: str) -> tuple[np.ndarray, np.ndarray]:
        if path not in cache[backend]:
            tiles = tile_frame(load_frame(path), s["tile_size"], s["overlap"])[0]
            if backend == "pytorch_fp32":
                with torch.no_grad():
                    e = encoder.embed(torch.from_numpy(tiles[None]))[0]
                    cache[backend][path] = (e.numpy(), encoder.head(e).squeeze(-1).numpy())
            else:
                cache[backend][path] = detectors[backend].embed(tiles)
        return cache[backend][path]

    rows = []
    for i in sorted(picks):
        row = table.iloc[i]
        seq = table[table["sequence_id"] == row["sequence_id"]]
        seq = seq[seq["timestamp"] <= row["timestamp"]].tail(n_frames)
        paths = list(seq["path"].astype(str))
        paths = [paths[0]] * (n_frames - len(paths)) + paths
        seconds = seq["timestamp"].map(lambda t: t.timestamp()).to_numpy()
        seconds = np.r_[[seconds[0]] * (n_frames - len(seconds)), seconds]
        dt = np.clip(np.diff(seconds), 0, None)[None].astype(np.float32)
        entry = {"label": int(row["offset_s"] >= 0)}
        for backend in backends:
            embs = [embedded(backend, p) for p in paths]
            if m3 is None:
                entry[backend] = float(_sigmoid(embs[-1][1].max()))
            elif backend == "pytorch_fp32":
                with torch.no_grad():
                    x = torch.from_numpy(np.stack([e for e, _ in embs])[None])
                    entry[backend] = float(torch.sigmoid(m3(x, torch.from_numpy(dt))[1][0]))
            else:
                stack = np.stack([e for e, _ in embs])[None]
                entry[backend] = float(_sigmoid(detectors[backend].head(stack, dt)[1]))
        rows.append(entry)
    labels = np.array([r["label"] for r in rows])
    reference = np.array([r["pytorch_fp32"] for r in rows])
    out = {"frames": len(rows), "split": split, "threshold": threshold}
    for name in backends:
        scores = np.array([r[name] for r in rows])
        out[name] = {
            "auc": round(frame_metrics(labels, scores)["auc"], 4),
            "max_abs_diff_vs_pytorch": round(float(np.abs(scores - reference).max()), 4),
            "decision_agreement": round(
                float(((scores >= threshold) == (reference >= threshold)).mean()), 4
            ),
        }
    return out


# --------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--encoder", type=Path, required=True, help="best.pt of the baseline.")
    parser.add_argument("--m3", type=Path, help="best.pt of M3 (encoder only without it).")
    parser.add_argument("--out", type=Path, default=Path("models/onnx"))
    parser.add_argument("--calibration-frames", type=Path, help="Folder of preprocessed frames.")
    parser.add_argument("--calibration-count", type=int, default=64)
    parser.add_argument("--calibration-method", choices=CALIBRATION_METHODS, default="percentile")
    parser.add_argument("--calibration-percentile", type=float, default=99.999)
    parser.add_argument("--eval-frames", type=Path, help="Frames root for the labelled check.")
    parser.add_argument("--splits", type=Path, help="I1 splits file (with --eval-frames).")
    parser.add_argument("--eval-split", default="test")
    parser.add_argument("--eval-count", type=int, default=200)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--threads", type=int, default=0, help="ONNX Runtime threads (0: auto).")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    import torch

    encoder, enc_settings = load_encoder(args.encoder)
    m3, m3_settings = load_m3(args.m3) if args.m3 else (None, None)
    n_frames = int(m3_settings["n_frames"]) if m3 is not None else 1

    report: dict = {"opset": OPSET, "torch": torch.__version__, "files": {}}
    tile = int(enc_settings["tile_size"])
    paths = {"encoder_fp32": export_encoder(encoder, args.out / "encoder.onnx", tile)}
    if m3 is not None:
        paths["m3_fp32"] = export_m3(
            m3, n_frames, m3_settings["n_tiles"], m3_settings["embedding_size"],
            args.out / "m3.onnx",
        )  # fmt: skip
    frames = (
        calibration_frames(args.calibration_frames, args.calibration_count)
        if args.calibration_frames
        else None
    )
    report["encoder_int8_method"] = quantize_encoder(
        paths["encoder_fp32"], args.out / "encoder_int8.onnx", frames, enc_settings,
        args.calibration_method, args.calibration_percentile,
    )  # fmt: skip
    paths["encoder_int8"] = args.out / "encoder_int8.onnx"
    if m3 is not None:
        report["m3_int8_method"] = quantize_m3(paths["m3_fp32"], args.out / "m3_int8.onnx")
        paths["m3_int8"] = args.out / "m3_int8.onnx"
    report["files"] = {name: {"path": p.as_posix(), "mb": file_mb(p)} for name, p in paths.items()}
    report["files"]["pytorch_checkpoints_mb"] = {
        "encoder": file_mb(args.encoder),
        **({"m3": file_mb(args.m3)} if args.m3 else {}),
    }

    detectors = {
        "onnx_fp32": OnnxDetector(paths["encoder_fp32"], paths.get("m3_fp32"), args.threads),
        "onnx_int8": OnnxDetector(paths["encoder_int8"], paths.get("m3_int8"), args.threads),
    }
    if m3 is not None:  # the head is small: INT8 encoder with the FP32 head may be the best mix
        detectors["onnx_int8_encoder_fp32_m3"] = OnnxDetector(
            paths["encoder_int8"], paths["m3_fp32"], args.threads
        )
    # parity on random tiles (or calibration frames when given)
    from emberwatch.temporal_detection.data.figlib import tile_frame

    rng = np.random.default_rng(0)
    if frames:
        tile_sets = [tile_frame(f, enc_settings["tile_size"], enc_settings["overlap"])[0]
                     for f in frames[: max(n_frames, 4)]]  # fmt: skip
    else:
        tile_sets = [rng.integers(0, 256, (45, tile, tile, 3), dtype=np.uint8) for _ in range(4)]
    dt = np.full((1, n_frames - 1), 60.0, dtype=np.float32)
    inputs = [([tile_sets[(i + j) % len(tile_sets)] for j in range(n_frames)], dt)
              for i in range(min(4, len(tile_sets)))]  # fmt: skip
    report["parity"] = {name: parity(encoder, m3, det, inputs) for name, det in detectors.items()}
    report["latency_per_frame_cpu"] = benchmark(
        encoder, m3, detectors, tile_sets[0], n_frames, args.repeats
    )
    report["torch_threads"] = torch.get_num_threads()
    if args.eval_frames and args.splits:
        report["labelled_frames"] = evaluate_on_frames(
            encoder, m3, detectors, args.eval_frames, args.splits, args.eval_split,
            args.eval_count, args.threshold, {**enc_settings, **(m3_settings or {})},
        )  # fmt: skip

    path = args.out / "export_report.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
