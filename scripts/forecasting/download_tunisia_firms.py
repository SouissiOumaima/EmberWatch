"""Download VIIRS 375 m active fire detections (NASA FIRMS) for the Tunisia case study.

The map key is read from the FIRMS_MAP_KEY environment variable and is never printed or
written to disk. FIRMS limits one request to 5 days, so each period is split in chunks.

Usage:
    python scripts/forecasting/download_tunisia_firms.py --out data/raw/tunisia
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
SOURCES = ("VIIRS_SNPP_SP", "VIIRS_NOAA20_SP")  # standard processing archive, 375 m

# name: (west, south, east, north, first day, last day)
AREAS: dict[str, tuple[float, float, float, float, date, date]] = {
    "melloula_tabarka": (8.45, 36.65, 9.15, 37.10, date(2023, 7, 15), date(2023, 8, 3)),
    "el_krib_siliana": (8.70, 36.15, 9.60, 36.60, date(2023, 7, 15), date(2023, 8, 3)),
}


def fetch_chunk(key: str, source: str, bbox: str, start: date, days: int) -> pd.DataFrame:
    url = f"{BASE_URL}/{key}/{source}/{bbox}/{days}/{start.isoformat()}"
    for attempt in range(3):
        try:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            break
        except requests.RequestException as exc:
            # str(exc) would contain the URL, hence the key: report the status only.
            status = getattr(getattr(exc, "response", None), "status_code", type(exc).__name__)
            if attempt == 2:
                raise SystemExit(f"FIRMS request failed ({source}, {start}): {status}") from None
            time.sleep(3)
    text = resp.text
    if not text.startswith("latitude"):
        raise SystemExit(f"Unexpected FIRMS answer for {source} {start}: {text[:80]!r}")
    return pd.read_csv(io.StringIO(text))


def download_area(key: str, name: str) -> pd.DataFrame:
    west, south, east, north, first, last = AREAS[name]
    bbox = f"{west},{south},{east},{north}"
    frames = []
    for source in SOURCES:
        day = first
        while day <= last:
            span = min(5, (last - day).days + 1)
            df = fetch_chunk(key, source, bbox, day, span)
            df["source"] = source
            frames.append(df)
            day += timedelta(days=span)
    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(
        subset=["latitude", "longitude", "acq_date", "acq_time", "satellite"]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw/tunisia"))
    args = parser.parse_args()

    key = os.environ.get("FIRMS_MAP_KEY", "").strip()
    if not key:
        sys.exit("Set the FIRMS_MAP_KEY environment variable first.")
    args.out.mkdir(parents=True, exist_ok=True)
    for name in AREAS:
        df = download_area(key, name)
        path = args.out / f"firms_viirs375_{name}.csv"
        df.to_csv(path, index=False)
        print(f"{name}: {len(df)} detections -> {path}")


if __name__ == "__main__":
    main()
