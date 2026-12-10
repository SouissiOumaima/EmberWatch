import json

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from emberwatch.frame_detection.error_gallery import (
    GALLERY_COLUMNS,
    M4_CATEGORIES,
    PROPOSAL_SOURCE,
    apply_proposals,
    crop_box,
    false_positive_boxes,
    iou,
    keep_validations,
    local_time,
)
from emberwatch.frame_detection.figlib_predictions import DETECTION_COLUMNS
from scripts.frame_detection.error_gallery_figlib import main

SEQ = "20200608_FIRE_rm-w-mobo-c"
CLOUD = [100.0, 50.0, 200.0, 100.0]
GLARE = [800.0, 10.0, 900.0, 60.0]


def _frames(seq=SEQ):
    # offsets -120, -60, 0: only the first two frames can give false positives
    boxes = [
        [[*CLOUD, 0.6], [*GLARE, 0.05]],  # glare below the threshold
        [[105.0, 52.0, 205.0, 98.0, 0.4], [*GLARE, 0.3]],
        [[*CLOUD, 0.9]],  # after ignition: not a false positive
    ]
    rows = []
    for i, (offset, bs) in enumerate(zip([-120, -60, 0], boxes, strict=True)):
        rows.append(
            {
                "sequence_id": seq,
                "fire_id": seq[:13],
                "camera_id": "rm-w-mobo-c",
                "frame": f"{1591632000 + i * 60}_{offset:+06d}.jpg",
                "timestamp": f"2020-06-08T18:0{i}:00Z",
                "offset_s": offset,
                "label": int(offset >= 0),
                "n_boxes": len(bs),
                "score": max(b[4] for b in bs),
                "boxes": json.dumps(bs),
                "persistence_score": [0.0, 0.4, 0.6][i],
            }
        )
    return pd.DataFrame(rows)


def test_iou():
    assert iou(CLOUD, CLOUD) == 1.0
    assert iou(CLOUD, GLARE) == 0.0
    assert iou([0, 0, 2, 2], [1, 0, 3, 2]) == pytest.approx(1 / 3)


def test_local_time_is_california():
    assert local_time("2020-06-08T18:00:00Z") == "2020-06-08 11:00:00 PDT"
    assert local_time("2020-01-08T18:00:00Z") == "2020-01-08 10:00:00 PST"


def test_false_positives_only_before_ignition_and_above_threshold():
    fp = false_positive_boxes(_frames(), 0.2, "val", width=1000, height=500)
    assert len(fp) == 3  # 2 cloud boxes + 1 glare box at 0.3; the 0.05 one and offset 0 excluded
    assert (fp["offset_s"] < 0).all() and (fp["score"] >= 0.2).all()
    # overlapping cloud boxes share a group, the glare box has its own
    assert fp.groupby("groupe_id").size().sort_values().tolist() == [1, 2]
    cloud = fp[fp["x1"] < 500]
    assert cloud["groupe_id"].nunique() == 1 and cloud["groupe_id"].iloc[0].endswith("/g00")
    first = fp.loc[fp["score"] == 0.6].iloc[0]
    assert (first["largeur"], first["hauteur"]) == (100.0, 50.0)
    assert (first["cx_rel"], first["cy_rel"]) == (0.15, 0.15)
    assert first["heure_locale"] == "2020-06-08 11:00:00 PDT"
    assert not first["alerte_persistance"]  # persistence score 0.0 < 0.2 at that frame
    assert fp.loc[fp["score"] == 0.3, "alerte_persistance"].item()


def test_proposals_are_marked_and_checked():
    fp = false_positive_boxes(_frames(), 0.2, "val", width=1000, height=500)
    gid = fp["groupe_id"].iloc[0]
    props = pd.DataFrame([{"groupe_id": gid, "categorie_proposee": "cloud", "note_ia": "x"}])
    out = apply_proposals(fp, props)
    hit = out["groupe_id"] == gid
    assert (out.loc[hit, "categorie_proposee"] == "cloud").all()
    assert (out.loc[hit, "source_proposition"] == PROPOSAL_SOURCE).all()
    assert (out.loc[~hit, "categorie_proposee"] == "").all()
    with pytest.raises(ValueError, match="taxonomy"):
        apply_proposals(fp, props.assign(categorie_proposee="smoke"))
    assert "other" in M4_CATEGORIES and len(M4_CATEGORIES) == 9


def test_validations_survive_a_rerun():
    fp = apply_proposals(false_positive_boxes(_frames(), 0.2, "val", 1000, 500), None)
    first = keep_validations(fp, None)
    assert tuple(first.columns) == GALLERY_COLUMNS
    assert (first["categorie_validee"] == "").all()
    edited = first.copy()
    edited.loc[0, "categorie_validee"] = "haze"
    again = keep_validations(fp, edited)
    assert again.loc[0, "categorie_validee"] == "haze"
    assert (again.loc[1:, "categorie_validee"] == "").all()


def test_crop_has_margin_and_red_outline():
    image = np.zeros((500, 1000, 3), dtype=np.uint8)
    crop = crop_box(image, CLOUD, margin=0.5)
    assert crop.shape[:2] == (100, 200)  # 50 % margin on each side
    assert (crop[25, 50:151] == [255, 0, 0]).all()
    edge = crop_box(image, [0, 0, 10, 10], min_side=96)  # clipped at the image border
    assert edge.shape[0] <= 500 and edge.shape[1] <= 1000


def test_script_writes_csv_crops_html_and_keeps_validations(tmp_path):
    det, frames_root, out = tmp_path / "det", tmp_path / "frames", tmp_path / "gallery"
    det.mkdir()
    for split, seq in [("val", SEQ), ("test", "20180717_otay_om-s-mobo-c")]:
        df = _frames(seq).drop(columns="persistence_score")
        df[list(DETECTION_COLUMNS)].to_csv(det / f"figlib_detections_{split}.csv", index=False)
        (frames_root / seq).mkdir(parents=True)
        for name in df["frame"]:
            Image.new("RGB", (1000, 500), "gray").save(frames_root / seq / name)
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"k": 2, "n": 5, "threshold": 0.2}), encoding="utf-8")
    args = [
        "--detections",
        str(det),
        "--selection",
        str(selection),
        "--frames",
        str(frames_root),
        "--out",
        str(out),
    ]
    assert main(args) == 0
    table = pd.read_csv(out / "false_positives.csv", keep_default_na=False, encoding="utf-8-sig")
    assert tuple(table.columns) == GALLERY_COLUMNS
    assert len(table) == 6 and set(table["split"]) == {"val", "test"}
    assert all((out / c).exists() for c in table["crop"])
    assert "proposée par IA, à valider" in (out / "index.html").read_text("utf-8")

    # a human fills one validation and saves with ";" (Excel in French); a rerun keeps it
    table.loc[0, "categorie_validee"] = "cloud"
    table.to_csv(out / "false_positives.csv", index=False, sep=";", encoding="utf-8-sig")
    gid = table.loc[0, "groupe_id"]
    pd.DataFrame([{"groupe_id": gid, "categorie_proposee": "fog_low_cloud"}]).to_csv(
        out / "propositions_ia.csv", index=False
    )
    assert main([*args, "--no-crops"]) == 0
    again = pd.read_csv(out / "false_positives.csv", keep_default_na=False, encoding="utf-8-sig")
    assert again.loc[again["box_id"] == table.loc[0, "box_id"], "categorie_validee"].item() == (
        "cloud"
    )
    assert (again.loc[again["groupe_id"] == gid, "categorie_proposee"] == "fog_low_cloud").all()
