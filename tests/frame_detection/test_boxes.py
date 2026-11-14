from pathlib import Path

import pytest

from emberwatch.common.contracts import Box
from emberwatch.frame_detection.data.boxes import (
    box_to_yolo,
    convert_dfire,
    split_counts,
    split_overlap,
    write_dataset_yaml,
    yolo_to_box,
)
from scripts.frame_detection.prepare_dfire import main as prepare_main

SMOKE = "0 0.500000 0.400000 0.200000 0.100000"
FIRE = "1 0.250000 0.750000 0.100000 0.200000"


def _make_dfire(root: Path, splits: dict[str, dict[str, list[str]]]) -> Path:
    """Build a tiny D-Fire-like tree: root/data/<split>/{images,labels}/<stem>.{jpg,txt}."""
    for split, files in splits.items():
        images = root / "data" / split / "images"
        labels = root / "data" / split / "labels"
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        for stem, lines in files.items():
            (images / f"{stem}.jpg").write_bytes(b"\xff\xd8 fake jpeg")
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


# --- prepare_dfire script -------------------------------------------------------------------


def test_prepare_script_end_to_end(tmp_path, capsys):
    src = _make_dfire(
        tmp_path / "raw",
        {"train": {"a": [SMOKE], "b": [FIRE]}, "val": {"c": [SMOKE]}, "test": {"d": []}},
    )
    dst = tmp_path / "out"
    assert prepare_main(["--src", str(src), "--dst", str(dst)]) == 0
    assert "4 images written" in capsys.readouterr().out
    assert (dst / "dataset.yaml").exists()

    # a second run must not mix with the previous output
    assert prepare_main(["--src", str(src), "--dst", str(dst)]) == 1
    assert prepare_main(["--src", str(src), "--dst", str(dst), "--overwrite"]) == 0


def test_prepare_script_missing_source(tmp_path):
    assert prepare_main(["--src", str(tmp_path / "nope"), "--dst", str(tmp_path / "out")]) == 1
