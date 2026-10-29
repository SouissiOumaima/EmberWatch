"""Download the Next Day Wildfire Spread (NDWS) dataset.

Source: https://www.kaggle.com/datasets/fantineh/next-day-wildfire-spread
Requires the Kaggle CLI and an API token (~/.kaggle/kaggle.json).
"""

from __future__ import annotations

import argparse
from pathlib import Path

KAGGLE_DATASET = "fantineh/next-day-wildfire-spread"
WILDFIRESPREADTS_URL = "https://doi.org/10.5281/zenodo.8006177"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw/ndws"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # TODO: run `kaggle datasets download -d KAGGLE_DATASET -p args.out --unzip`
    # and convert the TFRecords to numpy arrays in data/interim/ndws.
    # WildfireSpreadTS (multi-day) is hosted on Zenodo: WILDFIRESPREADTS_URL.
    raise NotImplementedError(f"download {KAGGLE_DATASET} into {args.out}")


if __name__ == "__main__":
    main()
