"""Download the Next Day Wildfire Spread (NDWS) dataset from Kaggle.

Source: https://www.kaggle.com/datasets/fantineh/next-day-wildfire-spread (CC BY 4.0, ~4 GB)
19 TFRecord files (train 15, eval 2, test 2), one 64 x 64 km sample at 1 km per record.

Credentials, in this order: a Kaggle API token in the KAGGLE_API_TOKEN environment variable or
in ~/.kaggle/access_token, then a legacy kaggle.json or KAGGLE_USERNAME / KAGGLE_KEY.
Keep the token outside the repository; the script never prints it.

Files already present with the expected size are skipped, so an interrupted run can be
restarted. The resume granularity is one file (~200 MB).

Usage:
    python scripts/forecasting/download_ndws.py --dry-run
    python scripts/forecasting/download_ndws.py --out data/raw/ndws
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from emberwatch.forecasting.data.tfrecord import count_records, example_feature_keys, iter_records

KAGGLE_DATASET = "fantineh/next-day-wildfire-spread"
SPLITS = ("train", "eval", "test")
TARGET_VARIABLE = "FireMask"
_FILE_PATTERN = re.compile(r"next_day_wildfire_spread_(train|eval|test)_\d+\.tfrecord$")

RemoteFile = tuple[str, int | None]


@dataclass
class NdwsSummary:
    files: dict[str, int] = field(default_factory=dict)
    samples: dict[str, int] = field(default_factory=dict)
    variables: list[str] = field(default_factory=list)

    @property
    def input_variables(self) -> list[str]:
        return [v for v in self.variables if v != TARGET_VARIABLE]


def split_of(filename: str) -> str | None:
    """Return the split (train, eval, test) encoded in an NDWS file name, or None."""
    match = _FILE_PATTERN.search(filename)
    return match.group(1) if match else None


def files_to_download(remote: Iterable[RemoteFile], out: Path) -> list[RemoteFile]:
    """Keep the remote files that are missing locally or have a different size."""
    pending = []
    for name, size in remote:
        local = out / name
        if not local.is_file() or (size is not None and local.stat().st_size != size):
            pending.append((name, size))
    return pending


def _non_empty_file(path: Path) -> bool:
    return path.is_file() and bool(path.read_text(encoding="utf-8").strip())


def kaggle_credentials_source(
    env: Mapping[str, str] | None = None, home: Path | None = None
) -> str | None:
    """Describe where Kaggle credentials were found, or return None.

    Same order as the kaggle client: API token (KAGGLE_API_TOKEN, then ~/.kaggle/access_token),
    then the legacy kaggle.json or KAGGLE_USERNAME + KAGGLE_KEY. Only the location is returned,
    never the secret.
    """
    env = os.environ if env is None else env
    home = Path.home() if home is None else home

    token = env.get("KAGGLE_API_TOKEN", "").strip()
    if token:
        # The variable holds either the token itself or the path of a file containing it.
        token_path = Path(token)
        try:
            is_path = token_path.exists()
        except OSError:
            is_path = False
        if not is_path:
            return "KAGGLE_API_TOKEN environment variable"
        if _non_empty_file(token_path):
            return f"{token_path} (from KAGGLE_API_TOKEN)"

    # The client always looks in ~/.kaggle for the token, whatever KAGGLE_CONFIG_DIR says.
    for name in ("access_token", "access_token.txt"):
        if _non_empty_file(home / ".kaggle" / name):
            return str(home / ".kaggle" / name)

    legacy_file = Path(env.get("KAGGLE_CONFIG_DIR") or home / ".kaggle") / "kaggle.json"
    if legacy_file.is_file():
        return f"{legacy_file} (legacy API key)"
    if env.get("KAGGLE_USERNAME") and env.get("KAGGLE_KEY"):
        return "KAGGLE_USERNAME / KAGGLE_KEY environment variables (legacy API key)"
    return None


def summarize(out: Path) -> NdwsSummary:
    """Count files and samples per split and read the variable names of the first record."""
    summary = NdwsSummary(
        files=dict.fromkeys(SPLITS, 0), samples=dict.fromkeys(SPLITS, 0)
    )
    for path in sorted(out.glob("*.tfrecord")):
        split = split_of(path.name)
        if split is None:
            continue
        summary.files[split] += 1
        summary.samples[split] += count_records(path)
        if not summary.variables:
            first = next(iter_records(path), None)
            if first is not None:
                summary.variables = example_feature_keys(first)
    return summary


def format_summary(summary: NdwsSummary) -> str:
    rows = [(split, summary.files[split], summary.samples[split]) for split in SPLITS]
    rows.append(("total", sum(summary.files.values()), sum(summary.samples.values())))
    lines = [f"{'split':<6} {'files':>5} {'samples':>8}"]
    lines += [f"{name:<6} {files:>5} {samples:>8}" for name, files, samples in rows]
    inputs = summary.input_variables
    lines.append(f"input variables ({len(inputs)}): {', '.join(inputs) or '-'}")
    lines.append(f"target: {TARGET_VARIABLE if TARGET_VARIABLE in summary.variables else '-'}")
    return "\n".join(lines)


_SETUP_HINT = (
    "Create an API token at https://www.kaggle.com/settings/api, then either set the\n"
    "KAGGLE_API_TOKEN environment variable or save the token in ~/.kaggle/access_token\n"
    "(%USERPROFILE%\\.kaggle\\access_token on Windows). See data/README.md."
)


def _kaggle_api(credentials: str):
    # Imported here: importing kaggle triggers authentication.
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    try:
        api.authenticate()
    except SystemExit:
        # The client exits when the token is rejected (invalid or expired).
        sys.exit(f"Kaggle rejected the credentials from {credentials}.\n{_SETUP_HINT}")
    return api


def list_remote_files(api) -> list[RemoteFile]:
    files: list[RemoteFile] = []
    token = None
    while True:
        response = api.dataset_list_files(KAGGLE_DATASET, page_token=token, page_size=100)
        files.extend((f.name, f.total_bytes) for f in response.files)
        token = response.next_page_token
        if not token:
            return files


def download(api, pending: list[RemoteFile], out: Path) -> None:
    for i, (name, size) in enumerate(pending, start=1):
        local = out / name
        print(f"[{i}/{len(pending)}] {name}")
        # Kaggle skips a local file that is newer than the remote one, even if it is partial.
        local.unlink(missing_ok=True)
        api.dataset_download_file(
            KAGGLE_DATASET, name, path=str(out), force=True, quiet=False, unzip=True
        )
        if not local.is_file():
            raise RuntimeError(f"{name} was not written to {out}")
        if size is not None and local.stat().st_size != size:
            raise RuntimeError(f"{name}: expected {size} bytes, got {local.stat().st_size}")


def _gb(n_bytes: int) -> str:
    return f"{n_bytes / 1e9:.2f} GB"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=Path("data/raw/ndws"))
    parser.add_argument(
        "--dry-run", action="store_true", help="List what would be downloaded, download nothing."
    )
    args = parser.parse_args()

    credentials = kaggle_credentials_source()
    print(f"Kaggle credentials: {credentials or 'not found'}")
    if credentials is None:
        print(_SETUP_HINT, file=sys.stderr)
        if not args.dry_run:
            sys.exit(2)
    else:
        api = _kaggle_api(credentials)
        remote = list_remote_files(api)
        pending = files_to_download(remote, args.out)
        pending_bytes = sum(size or 0 for _, size in pending)
        print(
            f"{KAGGLE_DATASET}: {len(remote)} files, "
            f"{len(remote) - len(pending)} already in {args.out}, "
            f"{len(pending)} to download ({_gb(pending_bytes)})"
        )
        if args.dry_run:
            for name, size in pending:
                print(f"  {name}  {_gb(size or 0)}")
        elif pending:
            args.out.mkdir(parents=True, exist_ok=True)
            download(api, pending, args.out)

    if args.out.is_dir():
        print(format_summary(summarize(args.out)))


if __name__ == "__main__":
    main()
