import json

import pandas as pd
import pytest

from emberwatch.frame_detection.gallery_validation import (
    FLAGGED,
    RANDOM,
    SAMPLE_COLUMNS,
    agreement,
    allocate,
    keep_validated,
    validation_html,
    validation_sample,
)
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


def test_html_lists_only_the_sample():
    sample = validation_sample(_table())
    page = validation_html(sample)
    assert page.count("class='b") == len(sample)
    assert "id='V01'" in page and "proposée par IA, à valider" in page


def test_agreement_per_stratum_and_weighted():
    table = _table()
    sample = validation_sample(table)
    filled = sample.copy()
    filled["categorie_validee"] = filled["categorie_proposee"]  # all agree...
    fog = filled["categorie_proposee"] == "fog_low_cloud"
    filled.loc[fog, "categorie_validee"] = "cloud"  # ...except every fog_low_cloud group
    filled.loc[filled.index[-1], "categorie_validee"] = ""  # one left unvalidated
    report = agreement(filled, table)
    assert report["groupes_non_valides"] == 1
    assert report[FLAGGED]["taux"] == 1.0
    rnd = report[RANDOM]
    assert rnd["n"] == 39
    # weighted: fog_low_cloud is 60 of 137 unflagged groups and always wrong
    assert rnd["taux_pondere"] == pytest.approx(1 - 60 / 137)
    assert report["confusion"]["cloud"]["fog_low_cloud"] == fog.sum()
    with pytest.raises(ValueError, match="taxonomy"):
        agreement(filled.assign(categorie_validee="smoke"), table)


def test_script_sample_then_agreement(tmp_path):
    table = _table()
    table.to_csv(tmp_path / "false_positives.csv", index=False, encoding="utf-8-sig")
    assert main(["sample", "--gallery", str(tmp_path)]) == 0
    sample = pd.read_csv(
        tmp_path / "validation_sample.csv", keep_default_na=False, encoding="utf-8-sig"
    )
    assert len(sample) == 43 and (sample["categorie_validee"] == "").all()
    assert (tmp_path / "validation.html").exists()

    sample["categorie_validee"] = sample["categorie_proposee"]
    sample.to_csv(tmp_path / "validation_sample.csv", index=False, sep=";", encoding="utf-8-sig")
    assert main(["sample", "--gallery", str(tmp_path)]) == 0  # rerun keeps the validations
    assert main(["agreement", "--gallery", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "validation_agreement.json").read_text("utf-8"))
    assert report[RANDOM]["taux"] == 1.0 and report[FLAGGED]["n"] == 3
