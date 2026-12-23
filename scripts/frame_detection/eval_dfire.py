"""Evaluate the YOLO smoke detector on the D-Fire test split and measure its throughput.

Reports mAP@0.5 (and mAP@0.5:0.95), precision and recall from `YOLO.val(split="test")`,
then end-to-end inference throughput (image read + preprocess + forward + NMS, batch 1)
on GPU and on CPU. Results are written to a JSON file next to the dataset.

The D-Fire test split shares near-duplicate frames with train (see report.json from
prepare_dfire.py), so the test mAP is likely optimistic; the report says so explicitly and
also gives mAP/precision/recall on the test images without a near-duplicate in train.

Example:
    python scripts/frame_detection/eval_dfire.py \
        --weights runs/frame_detection/yolov8s_smoke-2/weights/best.pt
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

DEFAULT_WEIGHTS = Path("runs/frame_detection/yolov8s_smoke-2/weights/best.pt")
DEFAULT_DATA = Path("data/processed/smoke_boxes/dataset.yaml")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16, help="Batch size for the mAP pass.")
    parser.add_argument(
        "--device",
        default="0",
        help="Device for mAP and the throughput pass: CUDA index such as 0, or cpu "
        "(then a single CPU throughput pass).",
    )
    parser.add_argument(
        "--throughput-images",
        type=int,
        default=300,
        help="Test images timed on each device (the CPU pass is slow, keep it modest).",
    )
    parser.add_argument("--warmup", type=int, default=10, help="Untimed images per device.")
    parser.add_argument("--skip-cpu", action="store_true", help="Only time the GPU.")
    parser.add_argument(
        "--out", type=Path, default=None, help="Default: eval_dfire_report.json next to --data."
    )
    parser.add_argument("--project", type=Path, default=Path("runs/frame_detection"))
    parser.add_argument("--name", default="eval_dfire_test")
    return parser.parse_args(argv)


def test_images(data_yaml: Path) -> list[Path]:
    """Sorted image paths of the `test` split declared in an Ultralytics dataset YAML."""
    spec = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    root = Path(spec.get("path") or data_yaml.parent)
    if not root.is_absolute():
        root = data_yaml.parent / root
    test_dir = root / spec["test"]
    return sorted(p for p in test_dir.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


def load_near_duplicates(prepare_report: Path) -> dict | None:
    """The `near_duplicates` section of prepare_dfire's report.json, or None if missing.

    The pairs are read from the CSV named by `pairs_file` (next to report.json); older
    reports that list the pairs inline are read as they are.
    """
    if not prepare_report.is_file():
        return None
    dup = json.loads(prepare_report.read_text(encoding="utf-8")).get("near_duplicates")
    if dup and "pairs" not in dup and dup.get("pairs_file"):
        with (prepare_report.parent / dup["pairs_file"]).open(encoding="utf-8", newline="") as f:
            pairs = [{**row, "distance": int(row["distance"])} for row in csv.DictReader(f)]
        dup = {**dup, "pairs": pairs}
    return dup


def test_train_near_duplicates(dup: dict) -> dict[str, int]:
    """Test images (`test/<name>`) with a near-duplicate in train -> closest distance."""
    with_train: dict[str, int] = {}
    for pair in dup["pairs"]:
        names = {pair["a"].split("/")[0]: pair["a"], pair["b"].split("/")[0]: pair["b"]}
        if set(names) == {"test", "train"}:
            name = names["test"]
            with_train[name] = min(with_train.get(name, 64), pair["distance"])
    return with_train


def write_clean_test_split(data_yaml: Path, keep: list[Path], stem: str) -> Path:
    """Write an image list and a dataset YAML whose `test` split is only `keep`.

    Ultralytics accepts a .txt file of image paths as a split and finds each label by
    swapping `images` for `labels` in the path, so no image or label is copied.
    """
    spec = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    list_path = data_yaml.parent / f"{stem}.txt"
    list_path.write_text("".join(f"{p.resolve().as_posix()}\n" for p in keep), encoding="utf-8")
    spec["test"] = list_path.resolve().as_posix()
    yaml_path = data_yaml.parent / f"dataset_{stem}.yaml"
    yaml_path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    return yaml_path


def leakage_note(prepare_report: Path) -> dict:
    """Summarise test/train near-duplicates from prepare_dfire's report.json."""
    note = {
        "warning": (
            "The D-Fire test split contains near-duplicates of train images (consecutive "
            "video frames, same fixed cameras), found by the pHash check of prepare_dfire.py. "
            "This test mAP is therefore probably optimistic and should not be read as "
            "performance on unseen cameras; HPWREN gives a fairer measure."
        ),
        "source": prepare_report.as_posix(),
    }
    if not prepare_report.is_file():
        note["details"] = "report.json not found: run prepare_dfire.py to quantify the overlap"
        return note
    dup = load_near_duplicates(prepare_report)
    if not dup:
        note["details"] = "report.json has no near_duplicates section (run without --no-phash)"
        return note
    with_train = test_train_near_duplicates(dup)
    n_test = dup["images_hashed"].get("test", 0)
    close = sum(d <= 2 for d in with_train.values())
    note.update(
        {
            "phash_max_distance": dup["max_distance"],
            "test_images": n_test,
            "test_images_with_train_near_duplicate": len(with_train),
            "test_images_with_train_near_duplicate_pct": round(100 * len(with_train) / n_test, 1)
            if n_test
            else None,
            "of_which_distance_le_2": close,
            "test_train_pairs": dup["by_split_pair"].get("test-train", 0),
        }
    )
    return note


def metrics_dict(metrics) -> dict:
    """mAP, precision and recall of an Ultralytics detection validation result."""
    box = metrics.box
    return {
        "mAP50": round(float(box.map50), 4),
        "mAP50_95": round(float(box.map), 4),
        "precision": round(float(box.mp), 4),
        "recall": round(float(box.mr), 4),
        "note": "precision/recall at the confidence that maximises F1 (Ultralytics val)",
    }


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def is_cpu(device: str) -> bool:
    return str(device).strip().lower() == "cpu"


def gpu_index(device: str) -> int:
    """First CUDA index of an Ultralytics device string: "0", "0,1", "cuda:1" or "cuda"."""
    first = str(device).strip().lower().removeprefix("cuda").lstrip(":").split(",")[0]
    return int(first) if first else 0


def throughput_devices(device: str, skip_cpu: bool) -> dict[str, str]:
    """Report key -> device for the throughput passes: one CPU pass at most, never labelled GPU."""
    if is_cpu(device):
        return {"cpu": "cpu"}
    return {"gpu": device} if skip_cpu else {"gpu": device, "cpu": "cpu"}


def measure_throughput(model, images: list[Path], device: str, imgsz: int, warmup: int) -> dict:
    """End-to-end images/second at batch 1, after `warmup` untimed images."""
    import torch

    def run(paths: list[Path]) -> list[dict]:
        # One call per image: a list source is batched as a whole by Ultralytics, which
        # is not batch 1 and runs out of memory on a few hundred images.
        speeds = []
        for path in paths:
            (result,) = model.predict(str(path), device=device, imgsz=imgsz, verbose=False)
            speeds.append(result.speed)
        return speeds

    cuda = not is_cpu(device)
    run(images[:warmup])
    if cuda:
        torch.cuda.synchronize()
    timed = images[warmup:]
    start = time.perf_counter()
    speeds = run(timed)
    if cuda:
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - start
    mean = {k: round(sum(s[k] for s in speeds) / len(speeds), 2) for k in speeds[0]}
    info = {
        "device": device,
        "images_timed": len(timed),
        "batch": 1,
        "seconds": round(elapsed, 2),
        "images_per_second": round(len(timed) / elapsed, 1),
        "mean_ms_per_image": mean,
    }
    if cuda:
        info["gpu"] = torch.cuda.get_device_name(gpu_index(device))
    else:
        info["cpu"] = platform.processor() or platform.machine()
        info["torch_threads"] = torch.get_num_threads()
    return info


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for path in (args.weights, args.data):
        if not path.is_file():
            raise SystemExit(f"error: {path} not found")
    out = args.out or args.data.parent / "eval_dfire_report.json"

    from ultralytics import YOLO

    model = YOLO(str(args.weights))

    def evaluate(data: Path, name: str):
        return model.val(
            data=str(data),
            split="test",
            imgsz=args.imgsz,
            batch=args.batch,
            device=args.device,
            plots=False,
            project=str(args.project.resolve()),
            name=name,
            exist_ok=True,
            verbose=False,
        )

    metrics = evaluate(args.data, args.name)
    images = test_images(args.data)

    # Same weights on the test images that have no near-duplicate in train.
    clean = None
    dup = load_near_duplicates(args.data.parent / "report.json")
    if dup:
        leaked = test_train_near_duplicates(dup)
        keep = [p for p in images if f"test/{p.name}" not in leaked]
        clean_yaml = write_clean_test_split(args.data, keep, "test_without_train_near_duplicates")
        clean_metrics = evaluate(clean_yaml, f"{args.name}_without_train_near_duplicates")
        clean = {
            **metrics_dict(clean_metrics),
            "test_images": len(keep),
            "excluded_test_images": len(images) - len(keep),
            "phash_max_distance": dup["max_distance"],
            "data": clean_yaml.as_posix(),
            "note": (
                "Test images with no pHash near-duplicate in train. Fairer than the full "
                "test split, but these images can still come from cameras seen in training."
            ),
        }
    n_timed = min(len(images), args.warmup + args.throughput_images)
    sample = images[:n_timed]

    throughput = {
        key: measure_throughput(model, sample, device, args.imgsz, args.warmup)
        for key, device in throughput_devices(args.device, args.skip_cpu).items()
    }

    report = {
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "weights": args.weights.as_posix(),
        "weights_sha256": sha256(args.weights),
        "data": args.data.as_posix(),
        "split": "test",
        "test_images": len(images),
        "imgsz": args.imgsz,
        "metrics": metrics_dict(metrics),
        "metrics_without_train_near_duplicates": clean,
        "val_speed_ms_per_image": {k: round(v, 2) for k, v in metrics.speed.items()},
        "throughput": throughput,
        "leakage": leakage_note(args.data.parent / "report.json"),
    }
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    m = report["metrics"]
    print(f"test images: {len(images)}")
    print(f"mAP@0.5: {m['mAP50']:.3f}  mAP@0.5:0.95: {m['mAP50_95']:.3f}")
    print(f"precision: {m['precision']:.3f}  recall: {m['recall']:.3f}")
    if clean:
        print(
            f"without train near-duplicates ({clean['test_images']} images): "
            f"mAP@0.5: {clean['mAP50']:.3f}  mAP@0.5:0.95: {clean['mAP50_95']:.3f}  "
            f"precision: {clean['precision']:.3f}  recall: {clean['recall']:.3f}"
        )
    for name, info in throughput.items():
        print(f"throughput {name}: {info['images_per_second']} img/s (batch 1)")
    leak = report["leakage"]
    if "test_images_with_train_near_duplicate" in leak:
        print(
            f"warning: {leak['test_images_with_train_near_duplicate']} test images "
            f"({leak['test_images_with_train_near_duplicate_pct']}%) have a near-duplicate "
            "in train: this mAP is probably optimistic"
        )
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
