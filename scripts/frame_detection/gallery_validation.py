r"""Validation sample of the false-positive gallery, and agreement once it is filled in.

`sample` (default) writes validation_sample.csv (one row per group: every group flagged
"À VÉRIFIER" plus a stratified random draw of the others, seed 0) and validation.html in the
gallery folder. The page shows one group at a time with a button per code (9 M4 categories,
vraie_fumee, incertain), saves the answers in the browser and downloads a validation_sample.csv
in the same format. categorie_validee is left empty and is never overwritten by a rerun.

`agreement`, to run after the human validation, compares proposed and validated categories
per stratum (vraie_fumee and incertain apart) and writes validation_agreement.json.

Examples:
    python scripts/frame_detection/gallery_validation.py sample
    python scripts/frame_detection/gallery_validation.py agreement \
        --sample ~/Downloads/validation_sample.csv
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_GALLERY = Path("data/interim/frame_detection/gallery")
DEFAULT_FRAMES = Path("data/interim/figlib_1040x1856")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", default="sample", choices=["sample", "agreement"])
    parser.add_argument("--gallery", type=Path, default=DEFAULT_GALLERY)
    parser.add_argument("--frames", type=Path, default=DEFAULT_FRAMES)
    parser.add_argument(
        "--sample",
        type=Path,
        default=None,
        help="Filled CSV to read for `agreement` (default: validation_sample.csv of the gallery).",
    )
    parser.add_argument("--n-random", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    return parser.parse_args(argv)


def _read(path: Path):
    import pandas as pd

    # sep=None sniffs "," or ";" (Excel in French saves with ";"), utf-8-sig drops a BOM
    return pd.read_csv(
        path, dtype=str, keep_default_na=False, sep=None, engine="python", encoding="utf-8-sig"
    )


def main(argv: list[str] | None = None) -> int:
    from PIL import Image

    from emberwatch.frame_detection.gallery_validation import (
        agreement,
        keep_validated,
        validation_sample,
    )
    from emberwatch.frame_detection.validation_page import validation_page

    args = parse_args(argv)
    table = _read(args.gallery / "false_positives.csv")
    sample_path = args.gallery / "validation_sample.csv"

    if args.command == "agreement":
        validated = _read(args.sample or sample_path)
        report = agreement(validated, table)
        out = args.gallery / "validation_agreement.json"
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    sample = validation_sample(table, n_random=args.n_random, seed=args.seed)
    previous = _read(sample_path) if sample_path.exists() else None
    sample = keep_validated(sample, previous)
    sample.to_csv(sample_path, index=False, lineterminator="\n", encoding="utf-8-sig")

    first = table.iloc[0]
    with Image.open(args.frames / first["sequence_id"] / first["frame"]) as im:
        width, height = im.size
    frames_href = Path(os.path.relpath(args.frames.resolve(), args.gallery.resolve())).as_posix()
    page = validation_page(sample, table, frames_href, width, height)
    (args.gallery / "validation.html").write_text(page, encoding="utf-8")
    flagged = int((sample["strate"] == "a_verifier").sum())
    print(
        f"{len(sample)} groups ({flagged} flagged, {len(sample) - flagged} random) -> "
        f"{sample_path}, {args.gallery / 'validation.html'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
