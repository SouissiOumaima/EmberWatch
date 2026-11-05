"""Build the FIgLib splits file (interface I1) and its no-leakage report.

Only sequence names are needed, not the images: the list comes from the HPWREN index
(--index-url) or from a local download (--local). Sequences are grouped by date, so a fire
never ends up in two splits, even when it is filed under several names.

By default, monochrome cameras ("-m") and night-time fires are left out, as in the
SmokeyNet paper. --exclude-iqeye also leaves out the older iqeye cameras, which take one
image every 2 minutes instead of every minute.

Examples:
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
    leakage_report,
    make_splits,
    parse_sequence_name,
    sequence_date,
    sequence_flags,
)

SPLITS = ("train", "val", "test")


def sequence_table(sequence_ids: list[str]) -> pd.DataFrame:
    """One row per sequence: ids, date and the exclusion flags."""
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
        "iqeye": table["iqeye"] & exclude_iqeye,
    }
    excluded = reasons["monochrome"] | reasons["night"] | reasons["iqeye"]
    counts = {reason: int(mask.sum()) for reason, mask in reasons.items()}
    return table[~excluded].reset_index(drop=True), counts


def report_markdown(
    splits: pd.DataFrame, report: dict, excluded: dict[str, int], source: str, seed: int
) -> str:
    dates = splits["sequence_id"].map(sequence_date)
    lines = [
        "# FIgLib splits: no-leakage report",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC from {source} (seed {seed}).",
        "Sequences are grouped by date: every sequence of a given day is in the same split.",
        "",
        f"**Result: {'no leakage' if report['ok'] else 'LEAKAGE FOUND'}**",
        "",
        "| Split | Sequences | Dates | Fire names | Cameras |",
        "| --- | --- | --- | --- | --- |",
    ]
    for split in SPLITS:
        part = splits["split"] == split
        lines.append(
            f"| {split} | {int(part.sum())} | {dates[part].nunique()} | "
            f"{splits.loc[part, 'fire_id'].nunique()} | {splits.loc[part, 'camera_id'].nunique()} |"
        )
    lines += [
        "",
        "Excluded before splitting: "
        + ", ".join(f"{count} {reason}" for reason, count in excluded.items())
        + ".",
    ]
    if not report["ok"]:
        lines += [
            "",
            f"Fires in several splits: {report['leaking_fires']}",
            f"Dates in several splits: {report['leaking_dates']}",
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--index-url", help="HPWREN index page listing the sequences.")
    source.add_argument("--local", type=Path, help="Folder of a local FIgLib download.")
    parser.add_argument("--out", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--report", type=Path, default=Path("docs/figlib_splits_report.md"))
    parser.add_argument("--val-frac", type=float, default=0.15)
    parser.add_argument("--test-frac", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=0)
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
    else:
        sequence_ids = []
        for folder in sorted(p for p in args.local.iterdir() if p.is_dir()):
            try:
                parse_sequence_name(folder.name)
            except ValueError:
                continue
            sequence_ids.append(folder.name)
        source_name = str(args.local)
    if not sequence_ids:
        print("No FIgLib sequence found.", file=sys.stderr)
        return 1

    table, excluded = select(
        sequence_table(sequence_ids), args.keep_monochrome, args.keep_night, args.exclude_iqeye
    )
    splits = make_splits(table, val_frac=args.val_frac, test_frac=args.test_frac, seed=args.seed)
    report = leakage_report(splits)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    splits.to_csv(args.out, index=False)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        report_markdown(splits, report, excluded, source_name, args.seed), encoding="utf-8"
    )

    counts = splits["split"].value_counts()
    print(f"{len(sequence_ids)} sequences found, {sum(excluded.values())} excluded {excluded}")
    print(" | ".join(f"{s}: {int(counts.get(s, 0))}" for s in SPLITS))
    print(f"Leakage check: {'OK' if report['ok'] else 'FAILED'}")
    print(f"Splits written to {args.out}, report to {args.report}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
