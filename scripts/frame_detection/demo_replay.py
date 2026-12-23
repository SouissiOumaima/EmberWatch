"""Defence demo: replay FIgLib test sequences through M2 and push the alert to the dashboard.

The script serves, in one process:
- the EmberWatch API in memory mode (http://127.0.0.1:8000), the one the dashboard reads;
- the preprocessed FIgLib frames (http://127.0.0.1:8001), shown as evidence frames.

Each sequence is replayed frame by frame (1 frame per second by default, i.e. one minute of
camera time per second): YOLO + SAHI on the frame, then the k-of-n rule frozen on val
(`persistence_selection.json`, 2 of 5). When the rule fires, the alert (I3) is stored and
broadcast with `publish_alert`, so it appears in the dashboard through the WebSocket.

Start the dashboard in another terminal (see docs/demo.md):
    cd frontend
    $env:VITE_USE_MOCKS="false"; $env:VITE_EVIDENCE_BASE_URL="http://127.0.0.1:8001"; npm run dev

Examples:
    python scripts/frame_detection/demo_replay.py
    python scripts/frame_detection/demo_replay.py --sequence 20180718_FIRE_syp-w-mobo-c
    python scripts/frame_detection/demo_replay.py --cached   # no GPU: cached detections
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [
    str(Path(__file__).resolve().parents[2]),
    str(Path(__file__).resolve().parents[2] / "src"),
]

DEMO_SEQUENCES = (
    "20180718_FIRE_syp-w-mobo-c",
    "20261015_HendersonFire_buff-s-mobo-c",
    "20180728_FIRE_rm-w-mobo-c",
)
DEFAULT_ROOT = Path("data/interim/figlib_1040x1856")
DEFAULT_SPLITS = Path("contracts/figlib_splits.csv")
DEFAULT_WEIGHTS = Path("runs/frame_detection/yolov8s_smoke-2/weights/best.pt")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_CACHE = Path("data/interim/frame_detection/figlib_detections_test.csv")
DEFAULT_LOG = Path("data/interim/frame_detection/demo_last_run.json")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sequence", nargs="+", default=list(DEMO_SEQUENCES))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Preprocessed FIgLib.")
    parser.add_argument("--splits", type=Path, default=DEFAULT_SPLITS, help="I1 split file.")
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--device", default=None, help="Default: cuda:0 if available.")
    parser.add_argument(
        "--cached",
        nargs="?",
        const=DEFAULT_CACHE,
        type=Path,
        default=None,
        help="Use the cached detections of predict_figlib.py instead of running the GPU.",
    )
    parser.add_argument("--fps", type=float, default=1.0, help="Replayed frames per second.")
    parser.add_argument(
        "--start-offset",
        type=int,
        default=-600,
        help="First frame, in seconds from ignition (default: 10 minutes before).",
    )
    parser.add_argument(
        "--after-alert",
        type=int,
        default=3,
        help="Frames still replayed after the alert before the next sequence (-1: to the end).",
    )
    parser.add_argument("--pause", type=float, default=5.0, help="Seconds between sequences.")
    parser.add_argument("--evidence", type=int, default=4, help="Evidence frames per alert.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000, help="API port.")
    parser.add_argument("--evidence-port", type=int, default=8001, help="Frame server port.")
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Wait for Enter before the replay starts (time to open the dashboard).",
    )
    parser.add_argument(
        "--keep-example",
        action="store_true",
        help="Keep the example alert and the example forecast of contracts/.",
    )
    parser.add_argument(
        "--dated-calibrations",
        nargs="?",
        type=Path,
        const=Path("src/emberwatch/geolocation/camera_calibrations.json"),
        default=None,
        help="Use the heading and tilt of the day (member 3's camera_calibrations.json) for the "
        "sequences it lists, as the worker's option of the same name (Whittier 2017 on syp-n).",
    )
    parser.add_argument(
        "--exit-when-done",
        action="store_true",
        help="Stop the servers at the end (default: keep them for the operator, Ctrl+C).",
    )
    parser.add_argument(
        "--allow-non-test",
        action="store_true",
        help="Allow sequences outside FIgLib test (the threshold was chosen on val).",
    )
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    return parser.parse_args(argv)


def demo_forecasts():
    """Forecast service holding only the records of FORECASTS_DIR, without the example of
    contracts/ (whose raster is not shipped): the forecast panel then lists the demo forecast
    only. The shared service module is not modified; its instance is replaced for this process."""
    from backend.app.forecasts import service as forecasts

    fresh = forecasts.ForecastService()
    fresh.seed_from_dir(forecasts.forecasts_dir())
    forecasts._service = fresh
    return fresh


def camera_for_sequence(cameras: dict, camera_id: str, sequence_id: str, calibrations=None):
    """Camera of an alert; with `calibrations`, the heading and tilt of the entry that lists
    exactly this sequence replace those of cameras.json (other sequences are unchanged)."""
    camera = cameras.get(camera_id)
    if camera is None or calibrations is None:
        return camera
    from emberwatch.geolocation.calibrations import calibrated_camera

    return calibrated_camera(camera, sequence_id=sequence_id, path=Path(calibrations))


def start_api(host: str, port: int) -> asyncio.AbstractEventLoop:
    """Serve the API in a background thread; return the loop the alerts must be published on."""
    import uvicorn

    from backend.app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_until_complete, args=(server.serve(),), daemon=True).start()
    for _ in range(100):
        if server.started:
            return loop
        time.sleep(0.1)
    raise RuntimeError(f"the API did not start on {host}:{port}")


class _QuietFrames(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def start_frame_server(root: Path, host: str, port: int) -> None:
    handler = functools.partial(_QuietFrames, directory=str(root.resolve()))
    server = ThreadingHTTPServer((host, port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def demo_environment() -> None:
    """Settings of the API the demo starts (in this process)."""
    os.environ["ALERTS_BACKEND"] = "memory"  # the demo never writes to a database
    # the dashboard may be opened as localhost or 127.0.0.1
    os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    # alerts are read and decided by logged-in users only (the replay posts in-process)
    os.environ.setdefault("EMBERWATCH_REQUIRE_LOGIN", "1")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    demo_environment()

    from backend.app.alerts.cameras import load_cameras
    from backend.app.alerts.publish import publish_alert
    from backend.app.alerts.service import get_alert_service
    from emberwatch.common.persistence import KOfNAlertRule
    from emberwatch.frame_detection.replay import (
        build_alert,
        cached_detector,
        replay,
        sequence_frames,
    )
    from emberwatch.geolocation.locate import locate
    from emberwatch.temporal_detection.data.figlib import index_sequences, load_splits
    from emberwatch.temporal_detection.frame_sizes import load_frame_sizes

    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    k, n, tau = selection["k"], selection["n"], selection["threshold"]
    splits = load_splits(args.splits).set_index("sequence_id")["split"]
    for seq in args.sequence:
        if splits.get(seq) != "test" and not args.allow_non_test:
            print(f"{seq}: not a FIgLib test sequence (use --allow-non-test)", file=sys.stderr)
            return 2
    index = index_sequences(args.root)
    cameras = load_cameras()
    # original (width, height) per sequence: old 4:3 frames are not stretched onto 3:2 cameras
    frame_sizes = load_frame_sizes()

    if args.cached is not None:
        detect = cached_detector(args.cached)
        source = f"cached detections ({args.cached})"
    else:
        from emberwatch.frame_detection.sahi_inference import detect_sliced
        from emberwatch.temporal_detection.data.figlib import load_frame

        def detect(path: Path):
            return detect_sliced(load_frame(path), args.weights, conf=0.05, device=args.device)

        first = sequence_frames(index, args.sequence[0], args.start_offset).iloc[0]
        detect(Path(first["path"]))  # load the model before the clock starts
        source = f"YOLO + SAHI live ({args.weights})"

    service = get_alert_service()
    if not args.keep_example:
        service.clear()
        demo_forecasts()
    loop = start_api(args.host, args.port)
    start_frame_server(args.root, args.host, args.evidence_port)
    print(f"API     http://{args.host}:{args.port}  (memory mode)")
    print(f"Frames  http://{args.host}:{args.evidence_port}")
    print(f"Rule    {k} of the last {n} frames with score >= {tau} (chosen on val)")
    print(f"Source  {source}")
    print("Open the dashboard (http://localhost:5173), then watch the alert arrive.\n")
    if args.wait:
        print("Press Enter to start the replay.", flush=True)
        sys.stdin.readline()

    runs = []
    for seq_no, seq in enumerate(args.sequence):
        if seq_no:
            time.sleep(args.pause)
        frames = sequence_frames(index, seq, args.start_offset)
        rule = KOfNAlertRule(k=k, n=n, threshold=tau)
        print(f"== {seq} ({len(frames)} frames from {args.start_offset // 60:+d} min)")
        seen: list[str] = []
        run = {"sequence_id": seq, "alert_offset_s": None, "frames": 0, "detect_s": []}
        left = None
        for step in replay_timed(replay, frames, detect, rule, run["detect_s"]):
            # wall clock at the end of this frame's processing (detection + rule): the start of
            # the alert latency, compared with the dashboard's display time by the e2e test
            processed_at = time.time()
            started = time.perf_counter()
            seen.append(f"{seq}/{Path(step.frame['path']).name}")
            run["frames"] += 1
            offset = int(step.frame["offset_s"])
            mark = "ALERT" if step.fired else ""
            print(
                f"  t={offset / 60:+6.1f} min  score={step.score:.3f}  hits={step.hits}/{n}  {mark}"
            )
            if step.fired:
                alert = build_alert(
                    step,
                    seen[-args.evidence :],
                    camera_for_sequence(
                        cameras, str(step.frame["camera_id"]), seq, args.dated_calibrations
                    ),
                    locate=locate,
                    frame_size=frame_sizes.get(seq),
                )
                asyncio.run_coroutine_threadsafe(publish_alert(alert), loop).result(timeout=10)
                published_at = time.time()
                run["alert_offset_s"] = offset
                run["alert_id"] = str(alert.alert_id)
                run["processed_at_ms"] = round(processed_at * 1000)
                run["published_at_ms"] = round(published_at * 1000)
                print(
                    f"  -> alert {alert.alert_id} published, {offset / 60:.1f} min after ignition"
                    f" (frame processed at {run['processed_at_ms']} ms,"
                    f" published at {run['published_at_ms']} ms, Unix time)"
                )
                left = args.after_alert
            elif left is not None:
                left -= 1
            if left == 0:
                break
            time.sleep(max(0.0, 1.0 / args.fps - (time.perf_counter() - started)))
        if run["alert_offset_s"] is None:
            print("  no alert on this sequence")
        runs.append(run)

    summary = [
        {
            "sequence_id": r["sequence_id"],
            "alert_offset_s": r["alert_offset_s"],
            "delay_min": None if r["alert_offset_s"] is None else r["alert_offset_s"] / 60,
            "frames": r["frames"],
            "mean_detect_s": round(sum(r["detect_s"]) / len(r["detect_s"]), 3)
            if r["detect_s"]
            else None,
            "alert_id": r.get("alert_id"),
            "processed_at_ms": r.get("processed_at_ms"),
            "published_at_ms": r.get("published_at_ms"),
        }
        for r in runs
    ]
    args.log.parent.mkdir(parents=True, exist_ok=True)
    args.log.write_text(
        json.dumps(
            {
                "source": source,
                "k": k,
                "n": n,
                "threshold": tau,
                "fps": args.fps,
                "start_offset_s": args.start_offset,
                "runs": summary,
            },
            indent=2,
        ),
        encoding="utf-8",
        newline="\n",
    )
    print("\nSummary (delay = alert time - labelled ignition):")
    for r in summary:
        delay = "no alert" if r["delay_min"] is None else f"{r['delay_min']:.1f} min"
        print(f"  {r['sequence_id']}: {delay}, {r['frames']} frames, {r['mean_detect_s']} s/frame")
    print(f"Written: {args.log}")
    if args.exit_when_done:
        return 0
    print("\nServers still running for the operator. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


def replay_timed(replay, frames, detect, rule, durations: list[float]):
    """`replay` with the time spent in `detect` recorded for each frame."""

    def timed(path: Path):
        started = time.perf_counter()
        try:
            return detect(path)
        finally:
            durations.append(time.perf_counter() - started)

    return replay(frames, timed, rule)


if __name__ == "__main__":
    raise SystemExit(main())
