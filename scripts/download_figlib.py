"""Download FIgLib (HPWREN Fire Ignition images Library) sequences.

Source: https://www.hpwren.ucsd.edu/FIgLib/ (index of sequences: HPWREN-FIgLib-Data/)
"""

from __future__ import annotations

import argparse
from pathlib import Path

FIGLIB_URL = "https://www.hpwren.ucsd.edu/FIgLib/HPWREN-FIgLib-Data/"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw/figlib"))
    parser.add_argument("--limit", type=int, default=None, help="Only the first N sequences.")
    parser.add_argument("--dry-run", action="store_true", help="List sequences only.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # TODO: parse the index at FIGLIB_URL, download each sequence tarball, extract into args.out
    # and write data/raw/figlib/index.csv (sequence_id, fire_id, camera_id, n_frames).
    raise NotImplementedError(f"download from {FIGLIB_URL} into {args.out}")


if __name__ == "__main__":
    main()
