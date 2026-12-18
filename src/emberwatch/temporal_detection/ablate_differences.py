"""Ablation of the frame differences in M3 (work package 1.5, specification: "ablation ...
with/without frame differences").

Trains M3 with the same settings and seeds twice, without and with the embedding
differences between consecutive frames (`SpatioTemporalHead(differences=True)`), on the same
embedding cache, and compares them at the threshold tuned on val (same rule as the other
M3 results: 2 of the last 3 frames). Several seeds, because one seed moves the sequence
metrics by a few points (section 3 of the M3 chapter).

Writes to `--out`:
    <variant>_seed<k>/        the usual train_m3 outputs of each run
    ablation_runs.csv         one row per run, split and model (val and test)
    ablation_summary.csv      mean and standard deviation over the seeds
    ablation_summary.md       the same as a Markdown table, for the report

Example (Kaggle, GPU, about 4 min per run):
    python -m emberwatch.temporal_detection.ablate_differences \\
        --cache /kaggle/input/emberwatch-embeddings-v1 --out /kaggle/working/ablation \\
        --n-frames 5 --seeds 0 1 2
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from emberwatch.temporal_detection.train_m3 import summary, train

COLUMNS = ["frame_auc", "seq_f1", "detected", "ttd_mean_min", "false_alarms_per_day"]


def run_ablation(cache: Path, out: Path, seeds: list[int], **settings) -> pd.DataFrame:
    rows = []
    for differences in (False, True):
        variant = "with_differences" if differences else "without_differences"
        for seed in seeds:
            print(f"\n=== {variant}, seed {seed}", flush=True)
            metrics = train(
                cache, out / f"{variant}_seed{seed}", seed=seed, differences=differences, **settings
            )
            table = summary(metrics)
            table = table[table["threshold"] == "tuned"].copy()
            table.insert(0, "variant", variant)
            table.insert(1, "seed", seed)
            table["tuned_threshold"] = [
                metrics[m]["tuned_threshold"] for m in table["model"]
            ]  # fmt: skip
            table["best_epoch"] = metrics["best_epoch"]
            rows.append(table)
    runs = pd.concat(rows, ignore_index=True)
    out.mkdir(parents=True, exist_ok=True)
    runs.to_csv(out / "ablation_runs.csv", index=False)
    return runs


def summarize(runs: pd.DataFrame) -> pd.DataFrame:
    """Mean and standard deviation over the seeds, for M3 with and without differences, and
    for the single-frame baseline (the same scores in every run: one row)."""
    m3 = runs[runs["model"] == "m3"].groupby(["variant", "split"])[COLUMNS]
    table = m3.mean().join(m3.std(ddof=1), rsuffix="_std").reset_index()
    table.insert(2, "seeds", m3.size().values)
    base = runs[(runs["model"] == "baseline")].drop_duplicates("split")
    base = base.assign(variant="baseline (top tile)", seeds=1)[
        ["variant", "split", "seeds", *COLUMNS]
    ]
    return pd.concat([table, base], ignore_index=True).round(3)


def markdown(table: pd.DataFrame) -> str:
    lines = [
        "| Variant | Split | Seeds | Frame AUC | Sequence F1 | Detected | Mean time to "
        "detection (min) | False alarms / camera-day |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in table.itertuples(index=False):
        cells = []
        for column in COLUMNS:
            value, spread = getattr(row, column), getattr(row, f"{column}_std", None)
            text = "-" if pd.isna(value) else f"{value:.3f}"
            if spread is not None and not pd.isna(spread):
                text += f" ± {spread:.3f}"
            cells.append(text)
        lines.append(f"| {row.variant} | {row.split} | {row.seeds} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("runs/ablation_differences"))
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    parser.add_argument("--n-frames", type=int, default=5)
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    runs = run_ablation(
        args.cache,
        args.out,
        args.seeds,
        n_frames=args.n_frames,
        epochs=args.epochs,
        batch_size=args.batch_size,
        workers=args.workers,
    )
    table = summarize(runs)
    table.to_csv(args.out / "ablation_summary.csv", index=False)
    text = markdown(table)
    (args.out / "ablation_summary.md").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
