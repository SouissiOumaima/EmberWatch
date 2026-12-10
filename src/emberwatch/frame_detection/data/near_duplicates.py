"""Perceptual-hash search for near-duplicate images across dataset splits.

File names cannot reveal that two consecutive frames of the same video ended up in `train`
and `test`. A perceptual hash (pHash) maps visually similar images to hashes that differ by
a few bits, so pairs within a small Hamming distance are reported as near-duplicates.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

from emberwatch.frame_detection.data.boxes import IMAGE_SUFFIXES

SPLITS = ("train", "val", "test")
HASH_SIZE = 8  # 8x8 pHash = 64-bit hash, held in a numpy uint64
_CHUNK = 1024


def _import_imagehash():
    """Import imagehash on first use, so this module loads without it (e.g. in CI)."""
    try:
        import imagehash
    except ModuleNotFoundError as error:
        raise ModuleNotFoundError(
            "the near-duplicate search needs the 'imagehash' package: "
            "pip install -r requirements/frame_detection.txt",
            name="imagehash",
        ) from error
    return imagehash


def phash_images(
    root: str | Path, splits: Iterable[str] = SPLITS, progress: bool = False
) -> tuple[dict[str, dict[str, int]], list[str]]:
    """pHash every image under `root/images/<split>`.

    Returns `{split: {file name: hash as int}}` and the list of unreadable files
    (as `split/name`), which are skipped instead of failing the whole run.
    """
    imagehash = _import_imagehash()
    root = Path(root)
    hashes: dict[str, dict[str, int]] = {}
    unreadable: list[str] = []
    for split in splits:
        split_dir = root / "images" / split
        if not split_dir.is_dir():
            continue
        files = sorted(p for p in split_dir.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
        if progress:
            from tqdm import tqdm

            files = tqdm(files, desc=f"phash {split}", unit="img")
        hashes[split] = {}
        for path in files:
            try:
                with Image.open(path) as image:
                    value = imagehash.phash(image, hash_size=HASH_SIZE)
            except (OSError, UnidentifiedImageError):
                unreadable.append(f"{split}/{path.name}")
                continue
            hashes[split][path.name] = int(str(value), 16)
    return hashes, unreadable


def _popcount(x: np.ndarray) -> np.ndarray:
    if hasattr(np, "bitwise_count"):  # numpy >= 2.0
        return np.bitwise_count(x)
    table = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    return table[x[..., None].view(np.uint8)].sum(axis=-1)


def cross_split_near_duplicates(
    hashes: dict[str, dict[str, int]], max_distance: int = 4
) -> list[dict[str, str | int]]:
    """Pairs of images from different splits whose hashes differ by at most `max_distance` bits.

    Pairs inside one split are not reported:
    they are not a leak. Sorted by distance, then by name.
    """
    pairs: list[dict[str, str | int]] = []
    for split_a, split_b in combinations(sorted(hashes), 2):
        names_a, names_b = list(hashes[split_a]), list(hashes[split_b])
        if not names_a or not names_b:
            continue
        values_a = np.array(list(hashes[split_a].values()), dtype=np.uint64)
        values_b = np.array(list(hashes[split_b].values()), dtype=np.uint64)
        for start in range(0, len(values_a), _CHUNK):
            block = values_a[start : start + _CHUNK]
            distances = _popcount(block[:, None] ^ values_b[None, :])
            for i, j in zip(*np.nonzero(distances <= max_distance), strict=True):
                pairs.append(
                    {
                        "a": f"{split_a}/{names_a[start + i]}",
                        "b": f"{split_b}/{names_b[j]}",
                        "distance": int(distances[i, j]),
                    }
                )
    return sorted(pairs, key=lambda p: (p["distance"], p["a"], p["b"]))


def near_duplicate_report(root: str | Path, max_distance: int = 4, progress: bool = False) -> dict:
    """pHash the splits of `root` and summarise cross-split near-duplicates for report.json.

    Distance 0-2 is typically consecutive frames of one video; higher distances also catch
    the same fixed camera on another day. `images_with_match` counts distinct images, since
    one frame of a static scene can match hundreds of others.
    """
    hashes, unreadable = phash_images(root, progress=progress)
    pairs = cross_split_near_duplicates(hashes, max_distance=max_distance)
    by_pair: dict[str, int] = {}
    by_distance: dict[str, int] = {}
    matched: dict[str, set[str]] = {split: set() for split in hashes}
    for pair in pairs:
        a, b = str(pair["a"]), str(pair["b"])
        split_a, split_b = a.split("/")[0], b.split("/")[0]
        by_pair[f"{split_a}-{split_b}"] = by_pair.get(f"{split_a}-{split_b}", 0) + 1
        by_distance[str(pair["distance"])] = by_distance.get(str(pair["distance"]), 0) + 1
        matched[split_a].add(a)
        matched[split_b].add(b)
    return {
        "method": "phash",
        "hash_bits": HASH_SIZE * HASH_SIZE,
        "max_distance": max_distance,
        "images_hashed": {split: len(values) for split, values in hashes.items()},
        "unreadable": unreadable,
        "count": len(pairs),
        "by_split_pair": by_pair,
        "by_distance": dict(sorted(by_distance.items(), key=lambda kv: int(kv[0]))),
        "images_with_match": {split: len(names) for split, names in matched.items()},
        "pairs": pairs,
    }
