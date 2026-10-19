"""Download the D-Fire smoke and fire bounding-box dataset (YOLO format).

Source: https://github.com/gaiasd/DFireDataset (download links in the repository README)
"""

from __future__ import annotations

import argparse
from pathlib import Path

DFIRE_REPO = "https://github.com/gaiasd/DFireDataset"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw/dfire"))
    parser.add_argument("--archive", type=Path, default=None, help="Use an already downloaded zip.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # TODO: download the train/test archives listed in the D-Fire README (or use --archive),
    # extract into args.out and check the images/labels counts.
    raise NotImplementedError(f"download from {DFIRE_REPO} into {args.out}")


if __name__ == "__main__":
    main()
