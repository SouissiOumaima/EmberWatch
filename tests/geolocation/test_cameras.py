import csv
import json
from collections import defaultdict
from pathlib import Path

import pytest

from emberwatch.common.contracts import CameraMeta

ROOT = Path(__file__).resolve().parents[2]
CAMERAS = ROOT / "src/emberwatch/geolocation/cameras.json"
SPLITS = ROOT / "contracts/figlib_splits.csv"
SHARED_BY_VIEWPOINT = ("lat", "lon", "height_m", "heading_deg", "tilt_deg")
FLAGGED = {"lo-s-mobo-c", "smer-tcs9-mobo-c"}

needs_splits = pytest.mark.skipif(not SPLITS.exists(), reason="I1 split file not merged yet")


@pytest.fixture(scope="module")
def document() -> dict:
    return json.loads(CAMERAS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def split_camera_ids() -> set[str]:
    with SPLITS.open(encoding="utf-8", newline="") as file:
        return {row["camera_id"] for row in csv.DictReader(file)}


def test_every_entry_is_a_valid_camera_under_its_own_id(document):
    for camera_id, entry in document["cameras"].items():
        assert CameraMeta.model_validate(entry).camera_id == camera_id


def test_quality_covers_every_camera(document):
    assert document["quality"].keys() == document["cameras"].keys()


def test_every_entry_has_a_viewpoint(document):
    for entry in document["cameras"].values():
        assert CameraMeta.model_validate(entry).viewpoint


def test_ids_of_a_viewpoint_keep_separate_entries(document):
    entries = document["cameras"]
    ids = {"lp-s-iqeye", "lp-s-mobo", "lp-s-mobo-c"}
    assert ids <= entries.keys()
    assert {entries[camera_id]["viewpoint"] for camera_id in ids} == {"lp-s"}


def test_renamed_sites_join_the_current_viewpoint(document):
    entries = document["cameras"]
    assert entries["lo-s-mobo-c"]["viewpoint"] == entries["mlo-s-mobo-c"]["viewpoint"] == "mlo-s"
    assert entries["sp-n-mobo-c"]["viewpoint"] == entries["stgo-n-mobo-c"]["viewpoint"] == "stgo-n"


def test_ids_of_a_viewpoint_share_position_and_orientation(document):
    groups = defaultdict(set)
    for entry in document["cameras"].values():
        groups[entry["viewpoint"]].add(tuple(entry[key] for key in SHARED_BY_VIEWPOINT))
    assert all(len(values) == 1 for values in groups.values())


def test_orientation_uncertain_defaults_to_false(document):
    assert (
        CameraMeta.model_validate(document["cameras"]["rm-n-mobo-c"]).orientation_uncertain is False
    )


def test_flagged_cameras_explain_their_uncertainty(document):
    flagged = {
        camera_id
        for camera_id, entry in document["cameras"].items()
        if CameraMeta.model_validate(entry).orientation_uncertain
    }
    assert flagged == FLAGGED
    for camera_id in flagged:
        quality = document["quality"][camera_id]
        assert quality["note"]
        assert quality["bearing_uncertainty_deg"] > 2


def test_unknown_heading_is_always_flagged(document):
    for camera_id, quality in document["quality"].items():
        if quality["heading"] == "unknown":
            assert camera_id in FLAGGED


@needs_splits
def test_every_split_camera_has_an_entry(document, split_camera_ids):
    assert split_camera_ids <= document["cameras"].keys()


@needs_splits
def test_no_entry_is_missing_from_the_split_file(document, split_camera_ids):
    assert document["cameras"].keys() <= split_camera_ids
