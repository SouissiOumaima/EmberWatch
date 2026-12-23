"""Error analysis of the missed fires (specification 11.1: missed fires by distance, smoke
colour and background).

Finds the test sequences that no alert detects (rule k of n at the tuned threshold, from the
I4 predictions of one or more models: a sequence is kept when every model misses it), and
for each of them writes:

- a contact sheet (JPEG): frames just before ignition and 5, 10, 20 and 30 min after, with
  the three tiles the encoder scores highest (red: first, orange: second and third) and the
  frame score of each model, plus a sixth panel with the difference between the frame at
  +20 min and the one before ignition (amplified), where new smoke shows as a bright patch;
- one row of `missed_fires.csv`: score profile after ignition (maximum, when, median,
  frames above the threshold), the highest score before ignition, and the score of the
  top tile on each panel.

The sheets are for a person to look at: distance and size of the smoke, its colour against
the background, haze, clouds, glare. They are not a result by themselves.

Example (same paths as the worker, baseline encoder in ONNX):
    python -m emberwatch.temporal_detection.missed_fires \\
        --predictions baseline_predictions_test.csv:0.70 m3_t5_predictions_test.csv:0.95 \\
        --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt \\
        --onnx onnx --out missed_fires
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.evaluate import sequence_table

PANEL_OFFSETS_MIN = (-1, 5, 10, 20, 30)
DIFFERENCE_AT_MIN = 20
PANEL_SIZE = (928, 520)  # half of the 1856 x 1040 preprocessed frame


def parse_predictions(specs: list[str]) -> list[tuple[str, pd.DataFrame, float]]:
    """`file.csv:threshold` -> (model_version, predictions, threshold)."""
    models = []
    for spec in specs:
        path, _, threshold = spec.rpartition(":")
        if not path:
            raise ValueError(f"expected file.csv:threshold, got {spec!r}")
        table = pd.read_csv(path)
        models.append((str(table["model_version"].iloc[0]), table, float(threshold)))
    return models


def missed_sequences(models, k: int = 2, n: int = 3) -> list[str]:
    """Sequences with a fire that no model detects with its rule."""
    missed = None
    for _, table, threshold in models:
        seq = sequence_table(table, k, n, threshold)
        ids = set(seq.loc[~seq["detected"].astype(bool), "sequence_id"])
        missed = ids if missed is None else missed & ids
    return sorted(missed or [])


def score_profile(table: pd.DataFrame, sequence_id: str, threshold: float) -> dict:
    rows = table[table["sequence_id"] == sequence_id].sort_values("offset_s")
    post, pre = rows[rows["offset_s"] >= 0], rows[rows["offset_s"] < 0]
    best = post["score"].idxmax() if len(post) else None
    return {
        "max_after": round(float(post["score"].max()), 3) if len(post) else None,
        "max_after_at_min": round(float(post.loc[best, "offset_s"]) / 60)
        if best is not None
        else None,
        "median_after": round(float(post["score"].median()), 3) if len(post) else None,
        "frames_above_after": int((post["score"] >= threshold).sum()),
        "frames_after": len(post),
        "max_before": round(float(pre["score"].max()), 3) if len(pre) else None,
        "frames_before": len(pre),
    }


def nearest(frames: pd.DataFrame, offset_min: float) -> pd.Series | None:
    """Frame closest to `offset_min` minutes after ignition (before ignition: the last one)."""
    if offset_min < 0:
        before = frames[frames["offset_s"] < 0]
        return before.iloc[-1] if len(before) else None
    after = frames[frames["offset_s"] >= 0]
    if after.empty:
        return None
    return after.iloc[int(np.argmin(np.abs(after["offset_s"].to_numpy() - offset_min * 60)))]


def _draw_panel(image, tiles, tile_scores, tile_size, title, lines):
    import cv2

    canvas = image.copy()
    order = np.argsort(tile_scores)[::-1][:3]
    for index in order[::-1]:  # draw the best last, on top
        x, y = tiles[index]
        colour = (0, 0, 255) if index == order[0] else (0, 165, 255)
        cv2.rectangle(
            canvas, (x, y), (x + tile_size, y + tile_size), colour, 6 if index == order[0] else 3
        )
        cv2.putText(canvas, f"{tile_scores[index]:.2f}", (x + 8, y + 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, colour, 3, cv2.LINE_AA)  # fmt: skip
    panel = cv2.resize(canvas, PANEL_SIZE, interpolation=cv2.INTER_AREA)
    return _caption(panel, [title, *lines])


def _caption(panel, lines):
    import cv2

    band = 24 * len(lines) + 10
    cv2.rectangle(panel, (0, 0), (panel.shape[1], band), (0, 0, 0), -1)
    for i, text in enumerate(lines):
        cv2.putText(panel, text, (10, 24 * (i + 1)), cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                    (255, 255, 255), 1, cv2.LINE_AA)  # fmt: skip
    return panel


def difference_panel(before: np.ndarray, after: np.ndarray, title: str) -> np.ndarray:
    """|after - before| in grey, stretched so that the 99.5th percentile is white."""
    import cv2

    diff = cv2.absdiff(
        cv2.cvtColor(after, cv2.COLOR_RGB2GRAY), cv2.cvtColor(before, cv2.COLOR_RGB2GRAY)
    )
    top = max(float(np.percentile(diff, 99.5)), 1.0)
    stretched = np.clip(diff.astype(np.float32) * (255.0 / top), 0, 255).astype(np.uint8)
    panel = cv2.resize(
        cv2.cvtColor(stretched, cv2.COLOR_GRAY2BGR), PANEL_SIZE, interpolation=cv2.INTER_AREA
    )
    return _caption(panel, [title, "bright = changed since the frame before ignition"])


def contact_sheet(sequence_id, frames, models, score_tiles, load, out: Path) -> dict:
    """Write the sheet of one sequence; return the top-tile score of each panel."""
    import cv2

    # scores of this sequence only: another camera of the same fire has the same timestamps
    scores = {
        name: table[table["sequence_id"] == sequence_id]
        .drop_duplicates("timestamp")
        .set_index("timestamp")["score"]
        for name, table, _ in models
    }
    panels, top_tiles, images = [], {}, {}
    for offset in PANEL_OFFSETS_MIN:
        frame = nearest(frames, offset)
        if frame is None:
            panels.append(_caption(np.zeros((PANEL_SIZE[1], PANEL_SIZE[0], 3), np.uint8),
                                   [f"{offset:+d} min: no frame"]))  # fmt: skip
            continue
        image = load(frame["path"])
        images[offset] = image
        tiles, tile_scores, tile_size = score_tiles(image, frame["timestamp"])
        top_tiles[offset] = round(float(np.max(tile_scores)), 3)
        stamp = pd.Timestamp(frame["timestamp"]).strftime("%Y-%m-%dT%H:%M:%SZ")
        model_lines = [
            f"{name}: {scores[name].get(stamp, float('nan')):.2f}" for name, _, _ in models
        ]
        title = f"{sequence_id}  {frame['offset_s'] / 60:+.0f} min"
        bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
        panels.append(_draw_panel(bgr, tiles, tile_scores, tile_size, title, model_lines))
    before = images.get(-1, images.get(5))
    after = images.get(DIFFERENCE_AT_MIN)
    if before is not None and after is not None:
        panels.append(
            difference_panel(before, after, f"difference +{DIFFERENCE_AT_MIN} min vs before")
        )
    else:
        panels.append(
            _caption(np.zeros((PANEL_SIZE[1], PANEL_SIZE[0], 3), np.uint8), ["no difference"])
        )
    sheet = np.vstack([np.hstack(panels[:3]), np.hstack(panels[3:6])])
    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / f"{sequence_id}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return top_tiles


def encoder_scorer(encoder: Path, onnx: Path | None):
    """Tile scores of the baseline encoder (the frame score of the baseline is their top)."""
    from emberwatch.temporal_detection.online import StreamingDetector

    detector = StreamingDetector(encoder, onnx_dir=onnx)

    def score(image: np.ndarray, timestamp) -> tuple[list, np.ndarray, int]:
        detector.reset("analysis")  # one frame at a time: no history
        result = detector.update("analysis", image, pd.Timestamp(timestamp).to_pydatetime())
        return detector.corners, np.asarray(result.tile_scores), detector.tile_size

    return score


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--predictions", nargs="+", required=True, help="file.csv:threshold")
    parser.add_argument("--frames-root", nargs="+", type=Path, required=True)
    parser.add_argument("--encoder", type=Path, required=True)
    parser.add_argument("--onnx", type=Path)
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("missed_fires"))
    args = parser.parse_args(argv)

    from emberwatch.temporal_detection.data.figlib import load_frame
    from emberwatch.temporal_detection.data.sequences import frame_table

    models = parse_predictions(args.predictions)
    missed = missed_sequences(models, args.k, args.n)
    print(f"{len(missed)} fires missed by every model: {missed}", flush=True)
    frames = frame_table(args.frames_root)
    frames = frames[frames["sequence_id"].isin(missed)]
    absent = sorted(set(missed) - set(frames["sequence_id"]))
    if absent:
        print(f"not on disk (no sheet): {absent}", flush=True)
    score_tiles = encoder_scorer(args.encoder, args.onnx)
    rows = []
    for sequence_id in missed:
        row = {"sequence_id": sequence_id}
        for name, table, threshold in models:
            for key, value in score_profile(table, sequence_id, threshold).items():
                row[f"{name}:{key}"] = value
        seq_frames = frames[frames["sequence_id"] == sequence_id].sort_values("offset_s")
        if len(seq_frames):
            tops = contact_sheet(sequence_id, seq_frames, models, score_tiles, load_frame, args.out)
            row.update({f"top_tile_{k:+d}min": v for k, v in tops.items()})
            print(f"  {sequence_id}: {args.out / (sequence_id + '.jpg')}", flush=True)
        rows.append(row)
    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(args.out / "missed_fires.csv", index=False)
    print(pd.DataFrame(rows).T.to_string(header=False))
    print(f"Written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
