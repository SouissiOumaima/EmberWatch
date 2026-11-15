import pandas as pd

from emberwatch.temporal_detection.data.figlib import SPLIT_COLUMNS
from scripts.temporal_detection import make_figlib_splits

# Real FIgLib names, including a monochrome copy, a night fire and an iqeye camera.
NAMES = [
    "20160604_FIRE_rm-n-mobo-c",
    "20160619_FIRE_lp-e-iqeye",
    "20170520_FIRE_om-s-mobo-c",
    "20190610_Pauma_bh-w-mobo-c",
    "20190610_Pauma_bh-w-mobo-m",
    "20200806_SpringsFire_lp-w-mobo-c",
    "20201202_BondFire-nightime_sp-w-mobo-c",
    "20220302-Jimfire-0921-stgo-e-mobo-c",
    "20220302-Jimfire-1101-stgo-s-mobo-c",
    "20230718.131911-FIRE-bh-w-mobo-c",
]


def _local_figlib(root, names, empty=()):
    """One folder per sequence with a single frame, except the `empty` ones."""
    for name in names:
        (root / name).mkdir(parents=True)
        if name not in empty:
            (root / name / "1465065968_+00000.jpg").write_bytes(b"jpg")
    return root


def test_sequence_table_flags():
    table = make_figlib_splits.sequence_table(NAMES).set_index("sequence_id")
    assert table.loc["20190610_Pauma_bh-w-mobo-m", "monochrome"]
    assert table.loc["20201202_BondFire-nightime_sp-w-mobo-c", "night"]
    assert table.loc["20160619_FIRE_lp-e-iqeye", "iqeye"]
    assert table.loc["20220302-Jimfire-0921-stgo-e-mobo-c", "date"] == "20220302"
    assert not table["empty"].any()


def test_known_empty_sequences_are_excluded():
    unusable = ["20250123_GilmanFire_tdllns-mobo-c", "20200831_FIRE_wc-n-mobo-c"]
    table = make_figlib_splits.sequence_table([*NAMES, *unusable])
    kept, excluded = make_figlib_splits.select(table, False, False, False)
    assert excluded["empty"] == 2
    assert not set(unusable) & set(kept["sequence_id"])


def test_default_selection_drops_monochrome_and_night_only():
    table = make_figlib_splits.sequence_table(NAMES)
    kept, excluded = make_figlib_splits.select(table, False, False, False)
    assert excluded == {"monochrome": 1, "night": 1, "empty": 0, "iqeye": 0}
    assert len(kept) == len(NAMES) - 2
    _, excluded = make_figlib_splits.select(table, True, True, True)
    assert excluded == {"monochrome": 0, "night": 0, "empty": 0, "iqeye": 1}


def test_main_from_local_folder(tmp_path):
    local = _local_figlib(tmp_path / "figlib", NAMES, empty={"20160604_FIRE_rm-n-mobo-c"})
    (local / "labels").mkdir()  # not a sequence: ignored
    out, report = tmp_path / "splits.csv", tmp_path / "report.md"
    args = ["--local", str(local), "--out", str(out), "--report", str(report)]
    args += ["--val-frac", "0.2", "--test-frac", "0.2"]

    assert make_figlib_splits.main(args) == 0

    splits = pd.read_csv(out)
    assert tuple(splits.columns) == SPLIT_COLUMNS
    assert len(splits) == len(NAMES) - 3
    assert "20160604_FIRE_rm-n-mobo-c" not in set(splits["sequence_id"])
    jimfire = splits[splits["sequence_id"].str.startswith("20220302")]
    assert jimfire["split"].nunique() == 1
    text = report.read_text(encoding="utf-8")
    assert "no leakage" in text
    assert "1 monochrome, 1 night, 1 empty, 0 iqeye" in text


def test_main_is_reproducible(tmp_path):
    local = _local_figlib(tmp_path / "figlib", NAMES)
    outputs = []
    for run in range(2):
        out = tmp_path / f"splits{run}.csv"
        args = ["--local", str(local), "--out", str(out), "--report", str(tmp_path / "r.md")]
        make_figlib_splits.main(args)
        outputs.append(out.read_text())
    assert outputs[0] == outputs[1]


def test_report_lists_empty_sequences(tmp_path):
    local = _local_figlib(tmp_path / "figlib", NAMES, empty={"20160604_FIRE_rm-n-mobo-c"})
    report = tmp_path / "report.md"
    args = ["--local", str(local), "--out", str(tmp_path / "s.csv"), "--report", str(report)]
    assert make_figlib_splits.main(args) == 0
    assert "left out): `20160604_FIRE_rm-n-mobo-c` (no frame on disk)." in (
        report.read_text(encoding="utf-8")
    )


def test_sequence_list_gives_the_same_split_as_a_local_folder(tmp_path):
    local = _local_figlib(tmp_path / "figlib", NAMES)
    names = tmp_path / "sequences.txt"
    names.write_text("# frozen list\n\n" + "\n".join(NAMES) + "\n", encoding="utf-8")
    outputs = []
    for source in (["--local", str(local)], ["--sequence-list", str(names)]):
        out = tmp_path / f"splits_{source[0][2:]}.csv"
        args = [*source, "--out", str(out), "--report", str(tmp_path / "r.md")]
        assert make_figlib_splits.main(args) == 0
        outputs.append(out.read_text())
    assert outputs[0] == outputs[1]


def test_frozen_sequence_list_of_the_repo():
    from pathlib import Path

    path = Path(__file__).parents[2] / "configs/temporal_detection/figlib_sequences.txt"
    names = [n for n in path.read_text(encoding="utf-8").splitlines() if n and n[0] != "#"]
    assert len(names) == len(set(names)) == 525
