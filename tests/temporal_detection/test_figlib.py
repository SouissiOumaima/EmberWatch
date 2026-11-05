import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection.data.figlib import (
    SPLIT_COLUMNS,
    camera_viewpoint,
    fire_groups,
    fire_name,
    index_sequences,
    leakage_report,
    make_splits,
    parse_frame_name,
    parse_sequence_name,
    sequence_flags,
    tile_frame,
    unseen_viewpoints,
)

# Real FIgLib names. The two 20220302 sequences are the same fire under two names
# (Jimfire-0921 and Jimfire-1101): they must stay in the same split.
SEQUENCES = {
    "20160604_FIRE_rm-n-mobo-c": 1465065308,
    "20170520_FIRE_lp-s-iqeye": 1495300000,
    "20200906-BobcatFire-wilson-e-mobo-c": 1599400000,
    "20220302-Jimfire-0921-stgo-e-mobo-c": 1646212860,
    "20220302-Jimfire-1101-stgo-s-mobo-c": 1646219000,
    "20230718.131911-FIRE-bh-w-mobo-c": 1689686400,
}
OFFSETS = [-120, -60, 0, 60, 120]


@pytest.fixture
def figlib_root(tmp_path):
    for name, start in SEQUENCES.items():
        seq = tmp_path / name
        seq.mkdir()
        for offset in OFFSETS:
            (seq / f"{start + offset}_{offset:+06d}.jpg").write_bytes(b"")
        (seq / "timelapse.mp4").write_bytes(b"")  # not a frame: ignored
    (tmp_path / "labels").mkdir()  # not a sequence: ignored
    return tmp_path


@pytest.mark.parametrize(
    ("name", "fire_id", "camera_id"),
    [
        ("20160604_FIRE_rm-n-mobo-c", "20160604_FIRE", "rm-n-mobo-c"),
        ("20160619_FIRE_lp-e-iqeye", "20160619_FIRE", "lp-e-iqeye"),
        ("20171207_Lilac_rm-s-mobo", "20171207_Lilac", "rm-s-mobo"),
        ("20190814_FIRE-pi-s-mobo-c", "20190814_FIRE", "pi-s-mobo-c"),
        ("20200906-BobcatFire-wilson-e-mobo-c", "20200906-BobcatFire", "wilson-e-mobo-c"),
        ("20220905-FairviewFire-smer-tcs3-mobo-c", "20220905-FairviewFire", "smer-tcs3-mobo-c"),
        ("20230718.131911-FIRE-bh-w-mobo-c", "20230718.131911-FIRE", "bh-w-mobo-c"),
        ("20231003.210106-Fallbrook_RV-rm-s-mobo-m", "20231003.210106-Fallbrook_RV", "rm-s-mobo-m"),
        ("20250123_GilmanFire_tdllns-mobo-c", "20250123_GilmanFire", "tdlln-s-mobo-c"),
        (
            "20200807_AppleFire-backfire-operation_hp-n-mobo-c",
            "20200807_AppleFire-backfire-operation",
            "hp-n-mobo-c",
        ),
    ],
)
def test_parse_sequence_name(name, fire_id, camera_id):
    assert parse_sequence_name(name) == (fire_id, camera_id)


@pytest.mark.parametrize("name", ["labels", "Tar", "20160604", "FIRE_rm-n-mobo-c"])
def test_parse_sequence_name_rejects_other_folders(name):
    with pytest.raises(ValueError):
        parse_sequence_name(name)


def test_sequence_flags():
    assert sequence_flags("20190610_Pauma_bh-w-mobo-m") == {"monochrome": True, "night": False}
    night = "20201202_BondFire-nightime_sp-w-mobo-c"
    assert sequence_flags(night) == {"monochrome": False, "night": True}


def test_parse_frame_name():
    timestamp, offset = parse_frame_name("1465065308_-02400.jpg")
    assert timestamp == datetime(2016, 6, 4, 18, 35, 8, tzinfo=UTC)
    assert offset == -2400
    assert parse_frame_name("1465065308_+00000.jpg")[1] == 0
    assert parse_frame_name("timelapse.mp4") is None


def test_index_lists_every_frame_in_time_order(figlib_root):
    index = index_sequences(figlib_root)
    assert len(index) == len(SEQUENCES) * len(OFFSETS)
    assert set(index["sequence_id"]) == set(SEQUENCES)
    for _, frames in index.groupby("sequence_id"):
        assert frames["timestamp"].is_monotonic_increasing


def test_frame_at_offset_zero_is_smoke(figlib_root):
    index = index_sequences(figlib_root)
    labels = dict(zip(index["offset_s"], index["label"], strict=False))
    assert labels == {-120: 0, -60: 0, 0: 1, 60: 1, 120: 1}


def test_index_can_exclude_sequences(figlib_root):
    index = index_sequences(figlib_root, exclude={"20160604_FIRE_rm-n-mobo-c"})
    assert "20160604_FIRE_rm-n-mobo-c" not in set(index["sequence_id"])


def test_index_missing_root(tmp_path):
    with pytest.raises(FileNotFoundError):
        index_sequences(tmp_path / "missing")


def test_splits_have_i1_columns_and_one_row_per_sequence(figlib_root):
    splits = make_splits(index_sequences(figlib_root), val_frac=0.25, test_frac=0.25)
    assert tuple(splits.columns) == SPLIT_COLUMNS
    assert len(splits) == len(SEQUENCES)
    assert set(splits["split"]) <= {"train", "val", "test"}


def test_splits_keep_each_fire_and_date_in_one_split(figlib_root):
    index = index_sequences(figlib_root)
    for seed in range(20):
        splits = make_splits(index, val_frac=0.25, test_frac=0.25, seed=seed)
        report = leakage_report(splits)
        assert report["ok"], report
        jimfire = splits[splits["sequence_id"].str.startswith("20220302")]
        assert jimfire["split"].nunique() == 1


def test_splits_are_reproducible(figlib_root):
    index = index_sequences(figlib_root)
    first = make_splits(index, seed=3)
    second = make_splits(index, seed=3)
    assert first.equals(second)


def test_leakage_report_detects_a_leak():
    splits = pd.DataFrame(
        {
            "sequence_id": [
                "20220302-Jimfire-0921-stgo-e-mobo-c",
                "20220302-Jimfire-1101-stgo-s-mobo-c",
            ],
            "fire_id": ["20220302-Jimfire-0921", "20220302-Jimfire-1101"],
            "camera_id": ["stgo-e-mobo-c", "stgo-s-mobo-c"],
            "split": ["train", "test"],
        }
    )
    report = leakage_report(splits)
    assert not report["ok"]
    assert report["leaking_fires"] == []  # different names...
    assert report["leaking_dates"] == ["20220302"]  # ...but the same day: caught
    assert report["leaking_groups"]


def test_invalid_fractions(figlib_root):
    with pytest.raises(ValueError):
        make_splits(index_sequences(figlib_root), val_frac=0.6, test_frac=0.5)


def test_tiling_matches_smokeynet_layout():
    frame = np.zeros((1040, 1856, 3), dtype=np.uint8)
    tiles, corners = tile_frame(frame, tile_size=224, overlap=20)
    assert tiles.shape == (45, 224, 224, 3)
    assert corners[0] == (0, 0)
    assert corners[-1] == (1040 - 224, 1856 - 224)


def test_tiles_cover_the_whole_frame():
    frame = np.zeros((500, 700, 3), dtype=np.uint8)
    _, corners = tile_frame(frame, tile_size=224, overlap=20)
    covered = np.zeros(frame.shape[:2], dtype=bool)
    for y, x in corners:
        covered[y : y + 224, x : x + 224] = True
    assert covered.all()


def test_tile_content_is_copied_from_the_frame():
    frame = np.arange(300 * 300 * 1, dtype=np.int32).reshape(300, 300, 1)
    tiles, corners = tile_frame(frame, tile_size=224, overlap=20)
    for tile, (y, x) in zip(tiles, corners, strict=True):
        assert np.array_equal(tile, frame[y : y + 224, x : x + 224])


@pytest.mark.parametrize(
    ("shape", "overlap"),
    [((100, 100, 3), 20), ((300, 300), 20), ((300, 300, 3), 224)],
)
def test_tiling_rejects_bad_inputs(shape, overlap):
    with pytest.raises(ValueError):
        tile_frame(np.zeros(shape), tile_size=224, overlap=overlap)


# --- preprocessing (needs OpenCV: skipped when it is not installed, as in the CI) ---


@pytest.mark.parametrize("shape", [(1536, 2048, 3), (2048, 3072, 3)])
def test_preprocess_gives_smokeynet_size(shape):
    pytest.importorskip("cv2")
    from emberwatch.temporal_detection.data.figlib import preprocess_frame

    out = preprocess_frame(np.zeros(shape, dtype=np.uint8))
    assert out.shape == (1040, 1856, 3)


def test_preprocess_removes_the_sky_rows():
    pytest.importorskip("cv2")
    from emberwatch.temporal_detection.data.figlib import preprocess_frame

    frame = np.zeros((1392, 1856, 3), dtype=np.uint8)
    frame[:352] = 255  # white sky band, exactly the rows that must go
    out = preprocess_frame(frame)
    assert out.max() == 0


def test_preprocessed_frame_is_returned_unchanged():
    pytest.importorskip("cv2")
    from emberwatch.temporal_detection.data.figlib import preprocess_frame

    frame = np.random.default_rng(0).integers(0, 255, (1040, 1856, 3), dtype=np.uint8)
    assert preprocess_frame(frame) is frame


def test_jpeg_round_trip_and_load_frame(tmp_path):
    pytest.importorskip("cv2")
    from emberwatch.temporal_detection.data.figlib import (
        decode_frame,
        encode_frame,
        load_frame,
        preprocess_jpeg,
    )

    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (1536, 2048, 3), dtype=np.uint8)
    frame[:, :, 0] = 200  # strong red channel: checks the RGB/BGR order
    raw = encode_frame(frame, quality=95)
    assert decode_frame(raw).shape == (1536, 2048, 3)
    assert abs(decode_frame(raw)[..., 0].mean() - 200) < 5

    small = preprocess_jpeg(raw)
    assert decode_frame(small).shape == (1040, 1856, 3)
    assert len(small) < len(raw)

    path = tmp_path / "dossier é" / "1465065308_-02400.jpg"  # non-ASCII path, as on Windows
    path.parent.mkdir()
    path.write_bytes(raw)
    assert load_frame(path).shape == (1040, 1856, 3)


def test_preprocess_rejects_bad_inputs():
    from emberwatch.temporal_detection.data.figlib import preprocess_frame

    with pytest.raises(ValueError):
        preprocess_frame(np.zeros((100, 100)))
    with pytest.raises(ValueError):
        preprocess_frame(np.zeros((100, 100, 3)), crop_top=2000)


# --- fire groups and held-out cameras ---


@pytest.mark.parametrize(
    ("camera_id", "viewpoint"),
    [
        ("lp-s-mobo-c", "lp-s"),
        ("lp-s-mobo-m", "lp-s"),
        ("lp-s-iqeye", "lp-s"),
        ("smer-tcs3-mobo-c", "smer-tcs3"),
        ("rm-s-mobo", "rm-s"),
        ("sp-n-mobo-c", "stgo-n"),  # old code of Santiago Peak
        ("ml-w-mobo-c", "mp-w"),
        ("lo-s-mobo-c", "mlo-s"),
        ("smer-tcs9-mobo-c", "smer-tcs9"),  # "smer" is not "sm"
    ],
)
def test_camera_viewpoint(camera_id, viewpoint):
    assert camera_viewpoint(camera_id) == viewpoint


CAMERAS_JSON = Path(__file__).parents[2] / "src/emberwatch/geolocation/cameras.json"


def _camera_entries(data) -> list[tuple[str, dict]]:
    """(camera_id, entry) pairs, whether cameras are a list or a map keyed by camera_id."""
    if isinstance(data, dict) and "cameras" in data:
        data = data["cameras"]
    pairs = data.items() if isinstance(data, dict) else ((None, e) for e in data)
    return [
        (entry.get("camera_id", key), entry)
        for key, entry in pairs
        if isinstance(entry, dict) and entry.get("camera_id", key)
    ]


@pytest.mark.skipif(not CAMERAS_JSON.exists(), reason="no camera metadata (I5)")
def test_camera_viewpoint_matches_camera_metadata():
    entries = _camera_entries(json.loads(CAMERAS_JSON.read_text(encoding="utf-8")))
    with_viewpoint = [(c, e["viewpoint"]) for c, e in entries if e.get("viewpoint")]
    assert with_viewpoint, "no camera with a viewpoint field"
    wrong = [(c, camera_viewpoint(c), v) for c, v in with_viewpoint if camera_viewpoint(c) != v]
    assert not wrong, f"(camera_id, ours, cameras.json): {wrong}"


@pytest.mark.parametrize(
    ("fire_id", "name"),
    [
        ("20210110_Borderfire", "border"),
        ("20200727_Border11Fire", "border"),
        ("20190715_MLOSouth2", "mlosouth"),
        ("20230718.131911-FIRE", ""),
        ("20160604_FIRE", ""),
        ("20231026.103052-prescribed", ""),
    ],
)
def test_fire_name(fire_id, name):
    assert fire_name(fire_id) == name


def test_fire_groups_link_multi_day_fires_but_not_generic_names():
    ids = [
        "20210110_Borderfire_lp-s-mobo-c",
        "20210113_Borderfire_pi-s-mobo-c",  # same name, 3 days later: same fire
        "20210125_Borderfire_om-e-mobo-c",  # same name, 15 days later: another fire
        "20190610_FIRE_bh-w-mobo-c",
        "20190612_FIRE_rm-w-mobo-c",  # generic name: not linked
        "20190612_Other_sm-n-mobo-c",  # same day as the previous one: linked
    ]
    group = fire_groups(ids, window_days=7)
    assert group[ids[0]] == group[ids[1]] != group[ids[2]]
    assert group[ids[3]] != group[ids[4]] == group[ids[5]]


def _many_sequences(n_days=28, step_days=2):
    """Two cameras of one site per fire, fires `step_days` apart (not linked if > 1)."""
    sites = [f"s{i}" for i in range(12)]
    rows = []
    start = datetime(2020, 1, 1)
    for i in range(n_days):
        site = sites[i % len(sites)]
        day = (start + timedelta(days=i * step_days)).strftime("%Y%m%d")
        for direction in ("n", "e"):
            name = f"{day}_FIRE_{site}-{direction}-mobo-c"
            fire_id, camera_id = parse_sequence_name(name)
            rows.append({"sequence_id": name, "fire_id": fire_id, "camera_id": camera_id})
    return pd.DataFrame(rows)


def test_held_out_viewpoints_never_appear_in_train_or_val():
    index = _many_sequences()
    for seed in range(10):
        splits = make_splits(index, val_frac=0.2, test_frac=0.3, seed=seed, unseen_frac=0.5)
        report = leakage_report(splits)
        assert report["ok"], report
        held_out = unseen_viewpoints(splits)
        assert held_out
        viewpoints = splits["camera_id"].map(camera_viewpoint)
        assert not set(viewpoints[splits["split"] != "test"]) & held_out
        assert report["unseen_test_sequences"] >= 0.5 * round(len(index) * 0.3) - 6


def test_unseen_frac_zero_keeps_the_plain_fire_split():
    splits = make_splits(_many_sequences(), val_frac=0.2, test_frac=0.3, seed=1, unseen_frac=0)
    assert leakage_report(splits)["ok"]


def test_invalid_unseen_frac():
    with pytest.raises(ValueError):
        make_splits(_many_sequences(), unseen_frac=1.5)


def test_fire_groups_link_consecutive_days_whatever_the_name():
    ids = [
        "20190924_FIRE_wc-e-mobo-c",
        "20190925_FIRE_wc-e-mobo-c",  # next day, generic name: may be the same fire
        "20190927_FIRE_hp-s-mobo-c",  # two days later, another camera: another fire
    ]
    group = fire_groups(ids)
    assert group[ids[0]] == group[ids[1]] != group[ids[2]]
    assert len(set(fire_groups(ids, adjacent_days=0, camera_days=0).values())) == 3


def test_fire_groups_link_same_camera_within_a_few_days():
    # real case: the 1 and 3 October 2019 fires were both seen by om-s, rm-w and smer-tcs9
    ids = [
        "20191001_FIRE_rm-w-mobo-c",
        "20191003_FIRE_rm-w-mobo-c",  # same viewpoint two days later
        "20191003_FIRE_om-s-mobo-c",  # same day as the previous one
        "20191008_FIRE_rm-w-mobo-c",  # same viewpoint, five days later: another fire
    ]
    group = fire_groups(ids)
    assert group[ids[0]] == group[ids[1]] == group[ids[2]] != group[ids[3]]
    assert len(set(fire_groups(ids, camera_days=1).values())) == 3


def test_no_consecutive_days_across_splits():
    # fires on alternating gaps of 1 and 3 days: every pair of consecutive days must stay together
    index = pd.concat(
        [
            _many_sequences(14, 4),
            _many_sequences(14, 4).assign(
                sequence_id=lambda d: [
                    (datetime.strptime(s[:8], "%Y%m%d") + timedelta(days=1)).strftime("%Y%m%d")
                    + s[8:]
                    for s in d["sequence_id"]
                ]
            ),
        ],
        ignore_index=True,
    )
    for seed in range(5):
        splits = make_splits(index, val_frac=0.2, test_frac=0.3, seed=seed)
        day = splits["sequence_id"].str[:8].map(lambda s: datetime.strptime(s, "%Y%m%d"))
        split_of_day = dict(zip(day, splits["split"], strict=False))
        for d, split in split_of_day.items():
            if d + timedelta(days=1) in split_of_day:
                assert split_of_day[d + timedelta(days=1)] == split
