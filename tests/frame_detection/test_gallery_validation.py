import json

import pandas as pd
import pytest
from PIL import Image

from emberwatch.frame_detection.gallery_validation import (
    FLAGGED,
    RANDOM,
    REAL_SMOKE,
    SAMPLE_COLUMNS,
    UNSURE,
    VALIDATION_CODES,
    agreement,
    allocate,
    keep_validated,
    validation_sample,
)
from emberwatch.frame_detection.validation_page import storage_key, validation_page
from scripts.frame_detection.gallery_validation import main

# proposed category -> number of unflagged groups
SIZES = {"cloud": 30, "fog_low_cloud": 60, "haze": 20, "other": 25, "sun_glare": 2}


def _table(n_flagged=3, boxes_per_group=2):
    rows, g = [], 0
    specs = [(cat, "note") for cat, n in SIZES.items() for _ in range(n)]
    specs += [("other", "À VÉRIFIER : fumée possible")] * n_flagged
    for cat, note in specs:
        gid = f"val/seq{g % 7}/g{g:03d}"
        for b in range(boxes_per_group):
            rows.append(
                {
                    "box_id": f"{gid}/{b}",
                    "groupe_id": gid,
                    "sequence_id": f"seq{g % 7}",
                    "camera_id": "rm-w-mobo-c",
                    "frame": f"{b}.jpg",
                    "offset_s": str(-600 + 60 * b),
                    "heure_locale": f"2020-06-08 10:0{b}:00 PDT",
                    "x1": "10",
                    "y1": "20",
                    "x2": "60",
                    "y2": "45",
                    "score": str(0.3 + 0.1 * b),
                    "crop": f"crops/{gid}_{b}.jpg",
                    "categorie_proposee": cat,
                    "note_ia": note,
                }
            )
        g += 1
    return pd.DataFrame(rows)


def test_allocate_gives_each_stratum_one_and_sums_to_n():
    alloc = allocate(pd.Series(SIZES), 40)
    assert alloc.sum() == 40 and (alloc >= 1).all()
    assert (alloc <= pd.Series(SIZES)).all()
    assert alloc["fog_low_cloud"] > alloc["haze"]  # proportional beyond the first one
    assert allocate(pd.Series({"a": 1, "b": 2}), 10).to_dict() == {"a": 1, "b": 2}  # capped
    assert allocate(pd.Series({"a": 5, "b": 9, "c": 1}), 2).to_dict() == {"a": 1, "b": 1, "c": 0}


def test_sample_has_all_flagged_plus_stratified_random_and_is_reproducible():
    table = _table()
    sample = validation_sample(table, n_random=40, seed=0)
    assert tuple(sample.columns) == SAMPLE_COLUMNS
    assert (sample["strate"] == FLAGGED).sum() == 3 and (sample["strate"] == RANDOM).sum() == 40
    assert sample["group_id"].is_unique and (sample["categorie_validee"] == "").all()
    assert sample["numero"].tolist()[:2] == ["V01", "V02"]
    assert sample.loc[0, "lien_crops"] == "validation.html#V01"
    assert sample.loc[0, "crops"].count(" | ") == 1  # two crops per group
    random_part = sample[sample["strate"] == RANDOM]
    assert set(random_part["categorie_proposee"]) == set(SIZES)  # every category drawn
    pd.testing.assert_frame_equal(sample, validation_sample(table, n_random=40, seed=0))
    assert not validation_sample(table, seed=1)["group_id"].equals(sample["group_id"])


def test_validations_are_kept_when_regenerating():
    sample = validation_sample(_table())
    filled = sample.copy()
    filled.loc[4, "categorie_validee"] = "haze"
    again = keep_validated(validation_sample(_table()), filled)
    assert again.loc[4, "categorie_validee"] == "haze"
    assert (again.drop(index=4)["categorie_validee"] == "").all()


def _page_data(page):
    start = page.index('<script id="data" type="application/json">') + len(
        '<script id="data" type="application/json">'
    )
    return json.loads(page[start : page.index("</script>", start)])


def test_page_embeds_the_sample_rows_and_preselects_nothing():
    table = _table()
    sample = validation_sample(table)
    page = validation_page(sample, table, "../frames", width=100, height=50)
    data = _page_data(page)
    assert data["columns"] == list(SAMPLE_COLUMNS)
    assert [c["code"] for c in data["codes"]] == list(VALIDATION_CODES)
    assert [c["key"] for c in data["codes"]] == [*"123456789", "0", "-"]
    assert data["storageKey"] == storage_key(sample)
    assert len(data["groups"]) == len(sample)
    first = data["groups"][0]
    assert first["row"] == sample.iloc[0].astype(str).to_dict()  # CSV row as is
    assert all(g["row"]["categorie_validee"] == "" for g in data["groups"])
    assert first["frame"]["box"] == [0.1, 0.4, 0.6, 0.9]  # best box, relative to 100 x 50
    assert first["frame"]["src"].startswith("../frames/seq")
    assert [b["offset_s"] for b in first["boxes"]] == [-600, -540]
    assert "Télécharger mes réponses" in page and "localStorage" in page


def test_storage_key_changes_with_the_sample():
    table = _table()
    assert storage_key(validation_sample(table, seed=0)) != storage_key(
        validation_sample(table, seed=1)
    )


def test_agreement_per_stratum_and_weighted():
    table = _table()
    sample = validation_sample(table)
    filled = sample.copy()
    filled["categorie_validee"] = filled["categorie_proposee"]  # all agree...
    fog = filled["categorie_proposee"] == "fog_low_cloud"
    filled.loc[fog, "categorie_validee"] = "cloud"  # ...except every fog_low_cloud group
    filled.loc[filled.index[-1], "categorie_validee"] = ""  # one left unvalidated
    report = agreement(filled, table)
    assert report["groupes"] == len(sample) and report["groupes_non_valides"] == 1
    taxo = report["accord_taxonomie"]
    assert taxo[FLAGGED]["taux"] == 1.0
    assert taxo[RANDOM]["n"] == 39
    # weighted: fog_low_cloud is 60 of 137 unflagged groups and always wrong
    assert taxo[RANDOM]["taux_pondere"] == pytest.approx(1 - 60 / 137)
    assert report["confusion"]["cloud"]["fog_low_cloud"] == fog.sum()
    with pytest.raises(ValueError, match="taxonomy"):
        agreement(filled.assign(categorie_validee="smoke"), table)


def test_real_smoke_and_unsure_are_apart_from_the_agreement():
    table = _table()
    sample = validation_sample(table)
    filled = sample.assign(categorie_validee=sample["categorie_proposee"])
    flagged = filled.index[filled["strate"] == FLAGGED]
    filled.loc[flagged[0], "categorie_validee"] = REAL_SMOKE
    filled.loc[flagged[1], "categorie_validee"] = UNSURE
    random_rows = filled.index[filled["strate"] == RANDOM]
    filled.loc[random_rows[0], "categorie_validee"] = REAL_SMOKE
    report = agreement(filled, table)
    smoke = report[REAL_SMOKE]
    assert smoke["n"] == 2 and smoke["par_strate"] == {FLAGGED: 1, RANDOM: 1}
    listed = smoke["groupes"][0]
    assert listed["group_id"] == filled.loc[flagged[0], "group_id"]
    assert (listed["premier_offset"], listed["dernier_offset"]) == ("-10 min", "-9 min")
    assert listed["premiere_heure_locale"] == "2020-06-08 10:00:00 PDT"
    assert report[UNSURE] == {"n": 1, "par_strate": {FLAGGED: 1}}
    # left out of the agreement: 3 flagged - 2, 40 random - 1, all others agree
    assert report["accord_taxonomie"][FLAGGED] == {"n": 1, "accords": 1, "taux": 1.0}
    assert report["accord_taxonomie"][RANDOM]["n"] == 39
    assert report["accord_taxonomie"][RANDOM]["taux"] == 1.0


def test_script_sample_then_agreement(tmp_path):
    table = _table()
    table.to_csv(tmp_path / "false_positives.csv", index=False, encoding="utf-8-sig")
    frames = tmp_path / "frames"
    for seq in table["sequence_id"].unique():
        (frames / seq).mkdir(parents=True)
        for name in ("0.jpg", "1.jpg"):
            Image.new("RGB", (100, 50), "gray").save(frames / seq / name)
    base = ["--gallery", str(tmp_path), "--frames", str(frames)]
    assert main(["sample", *base]) == 0
    sample = pd.read_csv(
        tmp_path / "validation_sample.csv", keep_default_na=False, encoding="utf-8-sig"
    )
    assert len(sample) == 43 and (sample["categorie_validee"] == "").all()
    page = (tmp_path / "validation.html").read_text("utf-8")
    assert _page_data(page)["groups"][0]["frame"]["src"].startswith("frames/seq")

    sample["categorie_validee"] = sample["categorie_proposee"]
    downloaded = tmp_path / "downloaded.csv"
    sample.to_csv(downloaded, index=False, encoding="utf-8-sig")
    assert main(["agreement", *base, "--sample", str(downloaded)]) == 0
    report = json.loads((tmp_path / "validation_agreement.json").read_text("utf-8"))
    assert report["accord_taxonomie"][RANDOM]["taux"] == 1.0
    assert report["accord_taxonomie"][FLAGGED]["n"] == 3

    sample.to_csv(tmp_path / "validation_sample.csv", index=False, sep=";", encoding="utf-8-sig")
    assert main(["sample", *base]) == 0  # rerun keeps the validations
    again = pd.read_csv(
        tmp_path / "validation_sample.csv", keep_default_na=False, encoding="utf-8-sig"
    )
    assert (again["categorie_validee"] == again["categorie_proposee"]).all()
