import json
import os
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from emberwatch.common.contracts import Box
from emberwatch.frame_detection.data.boxes import (
    box_counts,
    box_to_yolo,
    clip_yolo_box,
    convert_dfire,
    split_counts,
    split_overlap,
    write_dataset_yaml,
    yolo_to_box,
)
from emberwatch.frame_detection.data.near_duplicates import (
    cross_split_near_duplicates,
    near_duplicate_report,
    phash_images,
)
from scripts.frame_detection.prepare_dfire import main as prepare_main

SMOKE = "0 0.500000 0.400000 0.200000 0.100000"
FIRE = "1 0.250000 0.750000 0.100000 0.200000"


def _pattern(stem: str) -> np.ndarray:
    """A random 16x16 RGB pattern seeded by the file stem: distinct stems look unrelated."""
    rng = np.random.default_rng(zlib.crc32(stem.encode()))
    return rng.integers(0, 256, size=(16, 16, 3), dtype=np.uint8)


def _write_image(path: Path, pattern: np.ndarray) -> None:
    image = Image.fromarray(pattern).resize((96, 96), Image.Resampling.NEAREST)
    image.save(path, format="JPEG", quality=95)


def _near_copy(pattern: np.ndarray) -> np.ndarray:
    """The same scene slightly brighter, like the next frame of a static camera."""
    return np.clip(pattern.astype(int) + 6, 0, 255).astype(np.uint8)


def _make_dfire(root: Path, splits: dict[str, dict[str, list[str]]]) -> Path:
    """Build a tiny D-Fire-like tree: root/data/<split>/{images,labels}/<stem>.{jpg,txt}."""
    for split, files in splits.items():
        images = root / "data" / split / "images"
        labels = root / "data" / split / "labels"
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        for stem, lines in files.items():
            _write_image(images / f"{stem}.jpg", _pattern(stem))
            (labels / f"{stem}.txt").write_text("\n".join(lines), encoding="utf-8")
    return root


def _stems(root: Path, split: str) -> set[str]:
    return {p.stem for p in (root / "images" / split).glob("*.jpg")}


# --- box <-> YOLO -------------------------------------------------------------------------


def test_yolo_to_box_pixels():
    cls, box = yolo_to_box(SMOKE, width=640, height=480)
    assert cls == 0
    assert box.x1 == pytest.approx(256)
    assert box.x2 == pytest.approx(384)
    assert box.y1 == pytest.approx(168)
    assert box.y2 == pytest.approx(216)


def test_box_to_yolo_normalised():
    line = box_to_yolo(0, Box(x1=256, y1=168, x2=384, y2=216), width=640, height=480)
    assert line == SMOKE


@pytest.mark.parametrize("line", [SMOKE, FIRE, "0 0.05 0.95 0.1 0.1", "0 0.5 0.5 1.0 1.0"])
@pytest.mark.parametrize("size", [(640, 480), (1920, 1080), (333, 777)])
def test_yolo_box_round_trip(line, size):
    width, height = size
    cls, box = yolo_to_box(line, width, height)
    back = box_to_yolo(cls, box, width, height).split()
    assert int(back[0]) == int(line.split()[0])
    assert [float(v) for v in back[1:]] == pytest.approx(
        [float(v) for v in line.split()[1:]], abs=1e-6
    )


def test_box_round_trip_from_pixels():
    box = Box(x1=10.5, y1=20.25, x2=300.0, y2=200.75)
    _, back = yolo_to_box(box_to_yolo(0, box, 640, 480), 640, 480)
    for attr in ("x1", "y1", "x2", "y2"):
        assert getattr(back, attr) == pytest.approx(getattr(box, attr), abs=1e-3)


def test_yolo_to_box_clips_rounding_at_border():
    # cx - w/2 is a hair below zero in floating point
    _, box = yolo_to_box("0 0.1 0.5 0.2000000001 0.4", 640, 480)
    assert box.x1 == 0.0


def test_yolo_to_box_clips_a_box_overflowing_the_image():
    _, box = yolo_to_box("0 0.98 0.5 0.1 0.1", 640, 480)
    assert (box.x1, box.x2) == (pytest.approx(595.2), 640.0)


@pytest.mark.parametrize(
    "line", ["0 1.2 0.5 0.1 0.1", "0 -0.2 0.5 0.1 0.1", "0 0.5 1.5 0.1 0.1", "0 0.5 0.5 0.0 0.1"]
)
def test_yolo_to_box_outside_the_image_is_a_clear_error(line):
    with pytest.raises(ValueError, match="outside the 640x480 image"):
        yolo_to_box(line, 640, 480)


# --- convert_dfire --------------------------------------------------------------------------


def test_convert_keeps_smoke_only_and_negatives(tmp_path):
    src = _make_dfire(
        tmp_path / "raw",
        {
            "train": {"a": [SMOKE, FIRE], "b": [FIRE], "c": []},
            "val": {"d": [SMOKE]},
            "test": {"e": [FIRE, SMOKE]},
        },
    )
    dst = tmp_path / "out"
    assert convert_dfire(src, dst) == 5

    labels = dst / "labels"
    assert (labels / "train" / "dfire_a.txt").read_text() == SMOKE + "\n"
    assert (labels / "train" / "dfire_b.txt").read_text() == ""  # fire only -> negative
    assert (labels / "train" / "dfire_c.txt").read_text() == ""
    assert (labels / "test" / "dfire_e.txt").read_text() == SMOKE + "\n"
    assert (dst / "images" / "train" / "dfire_c.jpg").exists()


@pytest.mark.parametrize(
    ("box", "expected"),
    [
        # real D-Fire test label (WEB10769): width 1.0297 spills over both sides
        ((0.50546875, 0.3625, 1.0296875, 0.7083333), (0.5, 0.3625, 1.0, 0.7083333)),
        # height 1.0028 (WEB11090)
        ((0.54375, 0.5013889, 0.5375, 1.0027778), (0.54375, 0.5, 0.5375, 1.0)),
        # spills over the right edge only
        ((0.95, 0.5, 0.2, 0.2), (0.925, 0.5, 0.15, 0.2)),
        # spills over the top-left corner
        ((0.05, 0.05, 0.2, 0.2), (0.075, 0.075, 0.15, 0.15)),
    ],
)
def test_clip_yolo_box(box, expected):
    assert clip_yolo_box(*box) == pytest.approx(expected, abs=1e-6)


def test_clip_yolo_box_fully_outside():
    assert clip_yolo_box(1.2, 0.5, 0.1, 0.1) is None


def test_convert_clips_out_of_bounds_labels(tmp_path):
    inside = "0 0.3 0.3 0.2 0.2"
    spill = "0 0.50546875 0.3625 1.0296875 0.7083333333333334"
    gone = "0 1.5 0.5 0.1 0.1"
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [inside, spill, gone]}, "val": {}})
    dst = tmp_path / "out"
    convert_dfire(src, dst)
    lines = (dst / "labels" / "train" / "dfire_a.txt").read_text().splitlines()
    assert lines[0] == inside  # untouched lines are copied verbatim
    assert lines[1] == "0 0.500000 0.362500 1.000000 0.708333"
    assert len(lines) == 2  # the box fully outside the image is dropped
    for line in lines:
        assert all(0 <= float(v) <= 1 for v in line.split()[1:])


def test_convert_renumbers_kept_classes(tmp_path):
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [SMOKE, FIRE]}, "val": {}})
    dst = tmp_path / "out"
    convert_dfire(src, dst, keep_classes=(1,))
    assert (dst / "labels" / "train" / "dfire_a.txt").read_text() == "0" + FIRE[1:] + "\n"


def test_existing_val_split_is_kept(tmp_path):
    train = {f"tr{i:03d}": [SMOKE] for i in range(50)}
    val = {f"va{i:03d}": [SMOKE] for i in range(7)}
    src = _make_dfire(tmp_path / "raw", {"train": train, "val": val, "test": {"te": []}})
    dst = tmp_path / "out"
    convert_dfire(src, dst)

    assert _stems(dst, "val") == {f"dfire_{s}" for s in val}
    assert _stems(dst, "train") == {f"dfire_{s}" for s in train}
    assert _stems(dst, "test") == {"dfire_te"}


def test_val_carved_from_train_when_missing(tmp_path):
    train = {f"img{i:04d}": [SMOKE] for i in range(200)}
    src = _make_dfire(tmp_path / "raw", {"train": train, "test": {"te": []}})

    first, second, other_seed = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    convert_dfire(src, first, seed=0)
    convert_dfire(src, second, seed=0)
    convert_dfire(src, other_seed, seed=1)

    val = _stems(first, "val")
    assert 0 < len(val) < 60  # about 1 in 10
    assert val | _stems(first, "train") == {f"dfire_{s}" for s in train}
    assert val == _stems(second, "val")  # same seed, same split
    assert val != _stems(other_seed, "val")
    assert _stems(first, "test") == {"dfire_te"}


@pytest.mark.parametrize("with_val", [True, False])
def test_no_file_in_two_splits(tmp_path, with_val):
    splits = {
        "train": {f"tr{i:03d}": [SMOKE] for i in range(100)},
        "test": {f"te{i:03d}": [] for i in range(20)},
    }
    if with_val:
        splits["val"] = {f"va{i:03d}": [FIRE] for i in range(20)}
    src = _make_dfire(tmp_path / "raw", splits)
    dst = tmp_path / "out"
    convert_dfire(src, dst)

    assert split_overlap(dst) == {}
    names = [p.name for p in (dst / "images").rglob("*.jpg")]
    assert len(names) == len(set(names)) == 140 - (0 if with_val else 20)


def test_split_overlap_detects_leak(tmp_path):
    for split in ("train", "val"):
        (tmp_path / "images" / split).mkdir(parents=True)
        (tmp_path / "images" / split / "same.jpg").write_bytes(b"")
    (tmp_path / "images" / "train" / "only.jpg").write_bytes(b"")
    assert split_overlap(tmp_path) == {"same": ["train", "val"]}
    assert split_counts(tmp_path) == {"train": 2, "val": 1}


def test_write_dataset_yaml(tmp_path):
    text = write_dataset_yaml(tmp_path).read_text()
    assert "train: images/train" in text
    assert "val: images/val" in text
    assert "  0: smoke" in text
    assert "fire" not in text


def test_images_are_hard_linked_not_duplicated(tmp_path):
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [SMOKE]}, "val": {}})
    dst = tmp_path / "out"
    convert_dfire(src, dst)
    convert_dfire(src, dst)  # re-running over existing links is fine
    raw = src / "data" / "train" / "images" / "a.jpg"
    assert os.path.samefile(raw, dst / "images" / "train" / "dfire_a.jpg")


def test_images_are_copied_when_linking_fails(tmp_path, monkeypatch):
    def no_link(*_args):
        raise OSError("cross-device link")

    monkeypatch.setattr(os, "link", no_link)
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [SMOKE]}, "val": {}})
    dst = tmp_path / "out"
    assert convert_dfire(src, dst) == 1
    raw = src / "data" / "train" / "images" / "a.jpg"
    copy = dst / "images" / "train" / "dfire_a.jpg"
    assert not os.path.samefile(raw, copy)
    assert copy.read_bytes() == raw.read_bytes()


def test_box_counts_per_split(tmp_path):
    src = _make_dfire(
        tmp_path / "raw",
        {
            "train": {"a": [SMOKE, SMOKE, FIRE], "b": [FIRE], "c": []},
            "val": {"d": [SMOKE]},
            "test": {"e": []},
        },
    )
    dst = tmp_path / "out"
    convert_dfire(src, dst)
    assert box_counts(dst) == {
        "test": {"smoke": 0, "negative_images": 1},
        "train": {"smoke": 2, "negative_images": 2},
        "val": {"smoke": 1, "negative_images": 0},
    }


# --- near-duplicates (pHash) ----------------------------------------------------------------


def _split_tree(root: Path, files: dict[str, dict[str, np.ndarray]]) -> Path:
    for split, images in files.items():
        (root / "images" / split).mkdir(parents=True)
        for name, pattern in images.items():
            _write_image(root / "images" / split / name, pattern)
    return root


def test_phash_close_for_near_copy_and_far_for_other_image(tmp_path):
    pytest.importorskip("imagehash")
    base = _pattern("frame_001")
    root = _split_tree(
        tmp_path,
        {"train": {"a.jpg": base, "b.jpg": _near_copy(base), "c.jpg": _pattern("other")}},
    )
    hashes, unreadable = phash_images(root)
    h = hashes["train"]
    assert unreadable == []
    assert bin(h["a.jpg"] ^ h["b.jpg"]).count("1") <= 4
    assert bin(h["a.jpg"] ^ h["c.jpg"]).count("1") > 10


def test_cross_split_near_duplicates_found_despite_different_names(tmp_path):
    pytest.importorskip("imagehash")
    frame = _pattern("video_frame")
    root = _split_tree(
        tmp_path,
        {
            "train": {"vid_0001.jpg": frame, "x.jpg": _pattern("x")},
            "val": {"y.jpg": _pattern("y")},
            "test": {"vid_0002.jpg": _near_copy(frame), "z.jpg": _pattern("z")},
        },
    )
    assert split_overlap(root) == {}  # file names see nothing
    report = near_duplicate_report(root)
    assert report["count"] == 1
    assert report["by_split_pair"] == {"test-train": 1}
    pair = report["pairs"][0]
    assert {pair["a"], pair["b"]} == {"train/vid_0001.jpg", "test/vid_0002.jpg"}
    assert 0 <= pair["distance"] <= 4
    assert report["images_hashed"] == {"train": 2, "val": 1, "test": 2}
    assert report["images_with_match"] == {"train": 1, "val": 0, "test": 1}
    assert sum(report["by_distance"].values()) == 1


def test_near_duplicates_inside_one_split_are_not_reported(tmp_path):
    pytest.importorskip("imagehash")
    frame = _pattern("burst")
    root = _split_tree(
        tmp_path,
        {"train": {"a.jpg": frame, "b.jpg": _near_copy(frame)}, "val": {"c.jpg": _pattern("c")}},
    )
    assert near_duplicate_report(root)["count"] == 0


def test_cross_split_threshold_and_sorting():
    hashes = {"train": {"a": 0b0000, "b": 0xFFFF}, "val": {"c": 0b0111, "d": 0b0001}}
    assert cross_split_near_duplicates(hashes, max_distance=3) == [
        {"a": "train/a", "b": "val/d", "distance": 1},
        {"a": "train/a", "b": "val/c", "distance": 3},
    ]
    assert cross_split_near_duplicates(hashes, max_distance=0) == []


def test_unreadable_image_is_listed_not_fatal(tmp_path):
    pytest.importorskip("imagehash")
    root = _split_tree(tmp_path, {"train": {"ok.jpg": _pattern("ok")}})
    (root / "images" / "train" / "broken.jpg").write_bytes(b"not an image")
    hashes, unreadable = phash_images(root)
    assert list(hashes["train"]) == ["ok.jpg"]
    assert unreadable == ["train/broken.jpg"]


def test_missing_imagehash_gives_install_hint(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "imagehash", None)  # makes `import imagehash` fail
    root = _split_tree(tmp_path, {"train": {"a.jpg": _pattern("a")}})
    with pytest.raises(ModuleNotFoundError, match="requirements/frame_detection.txt"):
        phash_images(root)


# --- prepare_dfire script -------------------------------------------------------------------


def test_prepare_script_end_to_end(tmp_path, capsys):
    src = _make_dfire(
        tmp_path / "raw",
        {"train": {"a": [SMOKE], "b": [FIRE]}, "val": {"c": [SMOKE]}, "test": {"d": []}},
    )
    dst = tmp_path / "out"
    # the pHash part of the report is covered by the imagehash test below
    run = ["--src", str(src), "--dst", str(dst), "--no-phash"]
    assert prepare_main([*run, "--seed", "7"]) == 0
    out = capsys.readouterr().out
    assert "4 images written" in out
    assert "train: 2 images, 1 smoke boxes" in out
    assert (dst / "dataset.yaml").exists()

    report = json.loads((dst / "report.json").read_text(encoding="utf-8"))
    assert report["seed"] == 7
    assert report["classes"] == ["smoke"]
    assert report["images"] == {"test": 1, "train": 2, "val": 1}
    assert {s: c["smoke"] for s, c in report["boxes"].items()} == {"test": 0, "train": 1, "val": 1}
    assert report["split_overlap"] == {"count": 0, "files": {}}

    # a second run must not mix with the previous output
    assert prepare_main(run) == 1
    assert prepare_main([*run, "--overwrite"]) == 0


def test_prepare_script_reports_near_duplicates_without_failing(tmp_path):
    pytest.importorskip("imagehash")
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [SMOKE]}, "val": {}, "test": {"b": []}})
    # the test image is a near copy of the train image under another name
    _write_image(src / "data" / "test" / "images" / "b.jpg", _near_copy(_pattern("a")))
    dst = tmp_path / "out"
    assert prepare_main(["--src", str(src), "--dst", str(dst)]) == 0
    dup = json.loads((dst / "report.json").read_text(encoding="utf-8"))["near_duplicates"]
    assert dup["count"] == 1
    assert dup["unreadable"] == []
    # the pairs live in a CSV next to report.json, which keeps only the summary
    assert "pairs" not in dup and dup["pairs_file"] == "near_duplicates.csv"
    lines = (dst / "near_duplicates.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "a,b,distance" and len(lines) == 2
    a, b, _ = lines[1].split(",")
    assert {a, b} == {"train/dfire_a.jpg", "test/dfire_b.jpg"}


def test_prepare_script_no_phash(tmp_path):
    src = _make_dfire(tmp_path / "raw", {"train": {"a": [SMOKE]}, "val": {}})
    dst = tmp_path / "out"
    assert prepare_main(["--src", str(src), "--dst", str(dst), "--no-phash"]) == 0
    report = json.loads((dst / "report.json").read_text(encoding="utf-8"))
    assert "near_duplicates" not in report
    assert report["split_overlap"]["count"] == 0


def test_prepare_script_missing_source(tmp_path):
    assert prepare_main(["--src", str(tmp_path / "nope"), "--dst", str(tmp_path / "out")]) == 1
