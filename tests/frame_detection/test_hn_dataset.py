"""Fine-tuning set of lot 2.8: D-Fire train + mined tiles as images without boxes."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from emberwatch.frame_detection.hn_dataset import build_dataset, select_tiles

ROOT = Path(__file__).resolve().parents[2]


def review_csv(path: Path, decisions: list[str]) -> Path:
    rows = [
        {
            "tile_id": f"t{i}",
            "sequence_id": f"s{i % 2}",
            "offset_s": offset,
            "tile": f"tiles/s{i % 2}/t{i}.jpg",
            "decision": decision,
        }
        for i, (offset, decision) in enumerate(
            zip([-3000, -2000, -1000, -700], decisions, strict=True)
        )
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    for row in rows:
        (path.parent / row["tile"]).parent.mkdir(parents=True, exist_ok=True)
        (path.parent / row["tile"]).write_bytes(b"jpeg")
    return path


def dfire(root: Path) -> Path:
    for split in ("train", "val", "test"):
        (root / "images" / split).mkdir(parents=True)
        (root / "labels" / split).mkdir(parents=True)
    for name in ("a", "b"):
        (root / "images" / "train" / f"{name}.jpg").write_bytes(b"img")
        (root / "labels" / "train" / f"{name}.txt").write_text("0 0.5 0.5 0.1 0.1\n")
    return root


def test_reviewed_run_needs_every_tile_reviewed_and_keeps_only_garder(tmp_path):
    with pytest.raises(ValueError, match="not reviewed"):
        select_tiles(review_csv(tmp_path / "r.csv", ["garder", "", "", ""]), -600, False)
    path = review_csv(tmp_path / "r2.csv", ["garder", "retirer", "garder", "garder"])
    assert select_tiles(path, -1800, False)["tile_id"].tolist() == ["t0"]
    assert select_tiles(path, -600, False)["tile_id"].tolist() == ["t0", "t2", "t3"]


def test_unreviewed_run_takes_every_tile_before_the_offset(tmp_path):
    path = review_csv(tmp_path / "r.csv", ["", "", "", ""])
    assert select_tiles(path, -1800, True)["tile_id"].tolist() == ["t0", "t1"]


def test_dataset_links_dfire_train_and_adds_tiles_without_boxes(tmp_path):
    path = review_csv(tmp_path / "r.csv", ["", "", "", ""])
    tiles = select_tiles(path, -1800, True)
    out = tmp_path / "out"
    counts = build_dataset(dfire(tmp_path / "dfire"), tiles, tmp_path, out)
    assert counts == {"dfire_train": 2, "hard_negatives": 2}
    labels = sorted((out / "labels" / "train").iterdir())
    assert [p.read_text() for p in labels if p.name.startswith("figlib_hn_")] == ["", ""]
    assert (out / "labels" / "train" / "a.txt").read_text().startswith("0 ")
    assert (out / "images" / "train" / "a.jpg").stat().st_nlink == 2  # hard link, no copy
    yaml = (out / "dataset.yaml").read_text()
    assert "train: images/train" in yaml and "dfire/images/val" in yaml and "0: smoke" in yaml
    with pytest.raises(FileExistsError):
        build_dataset(tmp_path / "dfire", tiles, tmp_path, out)


def test_script_writes_a_manifest_marked_provisional(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "build_hn_dataset", ROOT / "scripts" / "frame_detection" / "build_hn_dataset.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    review = review_csv(tmp_path / "r.csv", ["", "", "", ""])
    args = ["--review", str(review), "--dfire", str(dfire(tmp_path / "dfire"))]
    assert script.main([*args, "--out", str(tmp_path / "o1")]) == 2  # not reviewed
    out = tmp_path / "o2"
    assert script.main([*args, "--out", str(out), "--unreviewed", "--max-offset", "-1800"]) == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["provisional_unreviewed"] is True and manifest["tiles"] == ["t0", "t1"]
