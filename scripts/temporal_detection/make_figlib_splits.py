"""Build the FIgLib splits file (interface I1) and its no-leakage report.

Only sequence names are needed, not the images: the list comes from a frozen list of names
(--sequence-list, the I1 reference), the live HPWREN index (--index-url) or a local download
(--local). HPWREN keeps adding sequences, so the I1 split is built from the frozen list.
Sequences of one fire (close dates, same fire name, or same camera within a few days) stay in
one split, and whole camera viewpoints are held out for test, so that test also measures
generalisation to cameras never seen in training.

By default, monochrome cameras ("-m") and night-time fires are left out, as in the
SmokeyNet paper. --exclude-iqeye also leaves out the older iqeye cameras, which take one
image every 2 minutes instead of every minute.

Examples:
    python scripts/temporal_detection/make_figlib_splits.py \
        --sequence-list configs/temporal_detection/figlib_sequences.txt
    python scripts/temporal_detection/make_figlib_splits.py --index-url <URL>
    python scripts/temporal_detection/make_figlib_splits.py --local data/raw/figlib \
        --out data/interim/splits.csv
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from emberwatch.temporal_detection.data.figlib import (
    EMPTY_SEQUENCES,
    camera_viewpoint,
    fire_groups,
    leakage_report,
    make_splits,
    parse_frame_name,
    parse_sequence_name,
    sequence_date,
    sequence_flags,
)

SPLITS = ("train", "val", "test")


def sequence_table(sequence_ids: list[str], empty: set[str] | None = None) -> pd.DataFrame:
    """One row per sequence: ids, date and the exclusion flags.

    `empty` lists sequences without frames (found on disk); the known empty sequences of
    HPWREN (`EMPTY_SEQUENCES`) are always flagged.
    """
    empty = (empty or set()) | set(EMPTY_SEQUENCES)
    rows = []
    for sequence_id in sorted(set(sequence_ids)):
        fire_id, camera_id = parse_sequence_name(sequence_id)
        rows.append(
            {
                "sequence_id": sequence_id,
                "fire_id": fire_id,
                "camera_id": camera_id,
                "date": sequence_date(sequence_id),
                "iqeye": "iqeye" in camera_id,
                "empty": sequence_id in empty,
                **sequence_flags(sequence_id),
            }
        )
    return pd.DataFrame(rows)


def select(
    table: pd.DataFrame, keep_monochrome: bool, keep_night: bool, exclude_iqeye: bool
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Drop the excluded sequences; return the kept ones and the count per reason."""
    reasons = {
        "monochrome": table["monochrome"] & (not keep_monochrome),
        "night": table["night"] & (not keep_night),
        "empty": table["empty"],
        "iqeye": table["iqeye"] & exclude_iqeye,
    }
    excluded = reasons["monochrome"] | reasons["night"] | reasons["empty"] | reasons["iqeye"]
    counts = {reason: int(mask.sum()) for reason, mask in reasons.items()}
    return table[~excluded].reset_index(drop=True), counts


def report_markdown(
    splits: pd.DataFrame,
    report: dict,
    excluded: dict[str, int],
    source: str,
    seed: int,
    window_days: int,
    camera_days: int = 3,
    empty: list[str] | None = None,
) -> str:
    dates = splits["sequence_id"].map(sequence_date)
    viewpoints = splits["camera_id"].map(camera_viewpoint)
    train_viewpoints = set(viewpoints[splits["split"] == "train"])
    lines = [
        "# FIgLib splits: no-leakage report",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC from {source} (seed {seed}).",
        "",
        "How the split is built:",
        "",
        "1. Sequences are grouped by fire: at most 1 day apart (any name, since many fires",
        f'   are filed as a generic "FIRE"), same fire name within {window_days} days, or same',
        f"   camera viewpoint within {camera_days} days. A whole group always goes to one split.",
        "2. Whole camera viewpoints (site + direction, any camera model) are held out for test,",
        "   so that test measures generalisation to cameras never seen in training (WP 1.8).",
        "3. The remaining groups fill test, then val, then train.",
        "",
        f"**Result: {'no leakage' if report['ok'] else 'LEAKAGE FOUND'}**",
        "",
        "| Split | Sequences | Dates | Fire names | Viewpoints | Viewpoints also in train "
        "| Sequences from new viewpoints |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for split in SPLITS:
        part = splits["split"] == split
        in_train = len(set(viewpoints[part]) & train_viewpoints) if split != "train" else "-"
        new = int((part & ~viewpoints.isin(train_viewpoints)).sum()) if split != "train" else "-"
        lines.append(
            f"| {split} | {int(part.sum())} | {dates[part].nunique()} | "
            f"{splits.loc[part, 'fire_id'].nunique()} | {viewpoints[part].nunique()} | "
            f"{in_train} | {new} |"
        )
    groups = splits["sequence_id"].map(
        fire_groups(list(splits["sequence_id"]), window_days, camera_days=camera_days)
    )
    multi_day = [
        sorted(splits.loc[groups == g, "sequence_id"])
        for g in sorted(set(groups))
        if dates[groups == g].nunique() > 1
    ]
    lines += [
        "",
        f"Held-out viewpoints (test only, {report['unseen_test_sequences']} test sequences): "
        + ", ".join(f"`{v}`" for v in report["unseen_viewpoints"])
        + ".",
        "",
        f"Groups spanning several days, kept in one split ({len(multi_day)}):",
        "",
        *[f"- {', '.join(f'`{s}`' for s in group)}" for group in multi_day],
        "",
        "Excluded before splitting: "
        + ", ".join(f"{count} {reason}" for reason, count in excluded.items())
        + ".",
        "",
        "Empty sequences (no labelled frame, left out): "
        + (
            ", ".join(
                f"`{e}` ({EMPTY_SEQUENCES.get(e, 'no frame on disk')})" for e in sorted(empty or [])
            )
            or "none"
        )
        + ".",
        "",
        "Camera name corrected: `tdllns-mobo-c` is read as `tdlln-s-mobo-c` (same site, day and",
        "fire as `20250123_GilmanFire_tdlln-s-mobo-c`; probably a duplicate upload).",
        "",
        "Old site codes merged with the new ones (same tower): `sp` = `stgo` (Santiago Peak),",
        "`ml` = `mp` (Monument Peak), `lo` = `mlo` (Mount Laguna Observatory).",
        "",
        "Known limits:",
        "",
        "- Held-out cameras are new viewpoints, not always new sites: another direction of the",
        "  same tower can be in train. `unseen_viewpoints()` gives the list used by the",
        "  unseen-camera metrics.",
        "- Groups only use names, dates and viewpoints. Two fires with different names more than",
        f"  {window_days} days apart can still share a camera (for example `20200727_Border11Fire`",
        "  and `20200806_BorderFire`, numbered CAL FIRE incidents 10 days apart): they are",
        "  treated as different fires.",
    ]
    if not report["ok"]:
        lines += [
            "",
            f"Fires in several splits: {report['leaking_fires']}",
            f"Dates in several splits: {report['leaking_dates']}",
            f"Fire groups in several splits: {report['leaking_groups']}",
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--index-url", help="HPWREN index page listing the sequences.")
    source.add_argument("--local", type=Path, help="Folder of a local FIgLib download.")
    source.add_argument(
        "--sequence-list",
        type=Path,
        help="Text file with one sequence id per line ('#' starts a comment).",
    )
    parser.add_argument("--out", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--report", type=Path, default=Path("docs/figlib_splits_report.md"))
    parser.add_argument("--val-frac", type=float, default=0.15)
    parser.add_argument("--test-frac", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--unseen-frac",
        type=float,
        default=0.5,
        help="Share of the test sequences that come from held-out cameras.",
    )
    parser.add_argument(
        "--window-days",
        type=int,
        default=7,
        help="Sequences with the same fire name this many days apart are one fire.",
    )
    parser.add_argument(
        "--camera-days",
        type=int,
        default=3,
        help="Sequences of the same camera viewpoint this many days apart are one fire.",
    )
    parser.add_argument("--keep-monochrome", action="store_true")
    parser.add_argument("--keep-night", action="store_true")
    parser.add_argument("--exclude-iqeye", action="store_true")
    args = parser.parse_args(argv)

    if args.index_url:
        try:  # run as a script, or imported from the tests
            from download_figlib import find_sequences
        except ModuleNotFoundError:
            from scripts.temporal_detection.download_figlib import find_sequences

        sequence_ids, source_name = list(find_sequences(args.index_url)), args.index_url
        empty = set()
    elif args.sequence_list:
        lines = args.sequence_list.read_text(encoding="utf-8").splitlines()
        sequence_ids = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
        source_name, empty = args.sequence_list.as_posix(), set()
    else:
        sequence_ids, empty = [], set()
        for folder in sorted(p for p in args.local.iterdir() if p.is_dir()):
            try:
                parse_sequence_name(folder.name)
            except ValueError:
                continue
            sequence_ids.append(folder.name)
            if not any(parse_frame_name(f.name) for f in folder.iterdir()):
                empty.add(folder.name)
        source_name = str(args.local)
    if not sequence_ids:
        print("No FIgLib sequence found.", file=sys.stderr)
        return 1

    table_all = sequence_table(sequence_ids, empty)
    table, excluded = select(
        table_all,
        args.keep_monochrome,
        args.keep_night,
        args.exclude_iqeye,
    )
    splits = make_splits(
        table,
        val_frac=args.val_frac,
        test_frac=args.test_frac,
        seed=args.seed,
        unseen_frac=args.unseen_frac,
        window_days=args.window_days,
        camera_days=args.camera_days,
    )
    report = leakage_report(splits, window_days=args.window_days, camera_days=args.camera_days)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    splits.to_csv(args.out, index=False)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        report_markdown(
            splits,
            report,
            excluded,
            source_name,
            args.seed,
            args.window_days,
            args.camera_days,
            sorted(set(table_all.loc[table_all["empty"], "sequence_id"])),
        ),
        encoding="utf-8",
    )

    counts = splits["split"].value_counts()
    print(f"{len(sequence_ids)} sequences found, {sum(excluded.values())} excluded {excluded}")
    print(" | ".join(f"{s}: {int(counts.get(s, 0))}" for s in SPLITS))
    print(
        f"Held-out cameras: {len(report['unseen_viewpoints'])} viewpoints, "
        f"{report['unseen_test_sequences']} test sequences"
    )
    print(f"Leakage check: {'OK' if report['ok'] else 'FAILED'}")
    print(f"Splits written to {args.out}, report to {args.report}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
