"""Check a FIgLib copy against the split: sequences found, frames, labels, intervals, gaps.

Works on a local download and on the Kaggle datasets (several roots, nested folders).

Examples:
    python scripts/temporal_detection/summarize_figlib.py data/interim/figlib_1040x1856
    python scripts/temporal_detection/summarize_figlib.py \\
        /kaggle/input/figlib-1040x1856-part1 /kaggle/input/figlib-1040x1856-part2 \\
        --out figlib_summary.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from emberwatch.temporal_detection.data.sequences import frame_table, sequence_summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("roots", nargs="+", type=Path, help="Folders holding the sequences.")
    parser.add_argument("--splits", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--out", type=Path, help="Write the per-sequence summary as CSV.")
    args = parser.parse_args(argv)

    splits = args.splits if args.splits.exists() else None
    frames = frame_table(args.roots, splits=splits)
    if frames.empty:
        print("No FIgLib frame found.", file=sys.stderr)
        return 1
    summary = sequence_summary(frames)

    by_split = summary.groupby("split").agg(
        sequences=("sequence_id", "size"),
        frames=("n_frames", "sum"),
        smoke=("n_smoke", "sum"),
        before=("n_before", "sum"),
        with_gaps=("n_gaps", lambda g: int((g > 0).sum())),
    )
    print(by_split.to_string())
    print()
    intervals = summary["interval_s"].round().value_counts().sort_index()
    print("Usual interval between frames (s): number of sequences")
    print(intervals.to_string())
    no_smoke = summary.loc[summary["n_smoke"] == 0, "sequence_id"].tolist()
    if no_smoke:
        print(f"\nSequences without any smoke frame: {no_smoke}")
    if args.out:
        summary.to_csv(args.out, index=False)
        print(f"\nSummary written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
