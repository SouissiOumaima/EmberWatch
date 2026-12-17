"""Analysis curves of M2 on FIgLib test (M4): PR curve, false alarms vs delay, false positives.

Also the operating points of the M4 requirement: for target frame recalls, the threshold is
chosen on val (expected values), then measured on test.

Reads the test detection cache and the rule chosen on val (persistence_selection.json); nothing
here chooses a threshold. Writes the figures to docs/figures/ and the numbers to
data/processed/frame_detection/figlib_analysis.{json,md}.

Example:
    python scripts/frame_detection/analysis_figlib.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_DETECTIONS = Path("data/interim/frame_detection/figlib_detections_test.csv")
DEFAULT_VAL = Path("data/interim/frame_detection/figlib_detections_val.csv")
TARGET_RECALLS = (0.70, 0.75, 0.80, 0.90)
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_FIGURES = Path("docs/figures")
DEFAULT_OUT = Path("data/processed/frame_detection")

BLUE, ORANGE = "#257de0", "#f47230"  # categorical slots 1 and 2 (validated pair)
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
MIN_DETECTED = 0.5  # delay curve: thresholds that detect at least half of the sequences


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument(
        "--val-detections", type=Path, default=DEFAULT_VAL, help="Val cache (operating points)."
    )
    parser.add_argument("--figures", type=Path, default=DEFAULT_FIGURES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def _axes(plt, title: str, xlabel: str, ylabel: str, size=(7.0, 4.6)):
    fig, ax = plt.subplots(figsize=size, dpi=150)
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel(xlabel, color=INK_2)
    ax.set_ylabel(ylabel, color=INK_2)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#bbbbbb")
    ax.tick_params(colors=INK_2)
    return fig, ax


def _save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, facecolor="white")


def main(argv: list[str] | None = None) -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from emberwatch.frame_detection.figlib_analysis import (
        by_box_size,
        by_camera,
        by_hour,
        delay_false_alarm_curve,
        false_positive_frames,
        operating_points,
        pr_curve,
    )
    from emberwatch.frame_detection.figlib_predictions import load_detections
    from emberwatch.frame_detection.persistence_baseline import add_persistence, sequence_metrics

    args = parse_args(argv)
    sel = json.loads(args.selection.read_text(encoding="utf-8"))
    frames = load_detections(args.detections)
    rules = {
        "Image seule": (1, 1, float(sel["single_frame_threshold"]), BLUE),
        f"{sel['k']} sur {sel['n']}": (
            int(sel["k"]),
            int(sel["n"]),
            float(sel["threshold"]),
            ORANGE,
        ),
    }
    args.figures.mkdir(parents=True, exist_ok=True)
    report = {
        "detections": str(args.detections),
        "n_frames": int(len(frames)),
        "n_sequences": int(frames["sequence_id"].nunique()),
        "rules": {},
    }

    # 1. Frame-level precision-recall curves, with the operating point chosen on val
    fig, ax = _axes(plt, "Précision-rappel image par image, FIgLib test", "Rappel", "Précision")
    pr = {}
    for name, (k, n, tau, colour) in rules.items():
        scored = add_persistence(frames, k, n)
        curve = pr_curve(scored["label"], scored["persistence_score"])
        pr[name] = curve
        point = curve[curve["threshold"] >= tau].iloc[-1]
        ax.plot(curve["recall"], curve["precision"], color=colour, linewidth=2, label=name)
        ax.plot(point["recall"], point["precision"], "o", color=colour, markersize=8,
                markeredgecolor="white", markeredgewidth=2)  # fmt: skip
        offset = (10, 8) if k > 1 else (-70, -16)
        ax.annotate(f"τ = {tau:.4f}", (point["recall"], point["precision"]),
                    textcoords="offset points", xytext=offset, color=INK, fontsize=8)  # fmt: skip
        report["rules"][name] = {
            "k": k,
            "n": n,
            "threshold_from_val": tau,
            "operating_point": {
                "precision": float(point["precision"]),
                "recall": float(point["recall"]),
            },  # fmt: skip
        }
        curve.to_csv(args.out / f"figlib_pr_curve_{k}of{n}.csv", index=False, lineterminator="\n")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.legend(frameon=False, loc="lower left")
    _save(fig, args.figures / "m2_pr_curve_test.png")
    plt.close(fig)

    # 2. False alarms per camera-day vs median delay
    fig, ax = _axes(
        plt,
        "Fausses alertes et délai de détection, FIgLib test",
        "Délai médian de détection après l'ignition (min)",
        "Fausses alertes par caméra-jour",
    )
    for name, (k, n, tau, colour) in rules.items():
        curve = delay_false_alarm_curve(frames, k, n)
        curve.to_csv(args.out / f"figlib_delay_fa_curve_{k}of{n}.csv", index=False,
                     lineterminator="\n")  # fmt: skip
        point = sequence_metrics(frames, k, n, tau)
        # a median delay over a handful of detected sequences means little: plot the
        # thresholds that still detect at least half of the sequences (all are in the CSV)
        curve = curve[curve["detection_rate"] >= MIN_DETECTED].sort_values("threshold")
        ax.plot(curve["median_delay_min"], curve["false_alarms_per_camera_day"], color=colour,
                linewidth=2, marker="o", markersize=3, label=name)  # fmt: skip
        ax.plot(point["median_delay_min"], point["false_alarms_per_camera_day"], "o",
                color=colour, markersize=9, markeredgecolor="white", markeredgewidth=2)  # fmt: skip
        report["rules"][name]["operating_point"].update(
            false_alarms_per_camera_day=point["false_alarms_per_camera_day"],
            median_delay_min=point["median_delay_min"],
            detection_rate=point["detection_rate"],
        )
        report["rules"][name]["delay_curve_points_plotted"] = int(len(curve))
    ax.set_yscale("symlog", linthresh=1)
    ax.legend(frameon=False, loc="upper right")
    note = (
        f"gros point : seuil choisi sur val ; seuils détectant ≥ {MIN_DETECTED:.0%} des "
        "séquences ; échelle log au-dessus de 1"
    )
    ax.text(0.99, 0.02, note,
            transform=ax.transAxes, ha="right", color=INK_2, fontsize=7)  # fmt: skip
    _save(fig, args.figures / "m2_fa_vs_delay_test.png")
    plt.close(fig)

    # 3. Where the false positives occur (boxes >= the retained threshold, before ignition)
    tau = float(sel["threshold"])
    fp = false_positive_frames(frames, tau)
    hours, cameras, sizes = by_hour(fp), by_camera(fp), by_box_size(fp)
    for table, name in ((hours, "hour"), (cameras, "camera"), (sizes, "box_size")):
        table.to_csv(args.out / f"figlib_fp_by_{name}.csv", index=False, lineterminator="\n")

    fig, ax = _axes(plt, f"Faux positifs avant l'ignition par heure locale (boîte ≥ {tau:.4f})",
                    "Heure locale (Californie) ; n = images observées",
                    "Part des images avec un faux positif")  # fmt: skip
    ax.bar(hours["hour"], hours["rate"], color=BLUE, width=0.8)
    for _, row in hours.iterrows():
        ax.annotate(f"n={int(row['frames'])}", (row["hour"], row["rate"]), ha="center",
                    xytext=(0, 3), textcoords="offset points", fontsize=6, color=INK_2)  # fmt: skip
    ax.set_xticks(hours["hour"])
    _save(fig, args.figures / "m2_fp_by_hour_test.png")
    plt.close(fig)

    top = cameras.head(20).iloc[::-1]
    fig, ax = _axes(plt, "Faux positifs avant l'ignition par caméra (20 caméras les plus touchées)",
                    "Part des images avant l'ignition avec un faux positif", "",
                    size=(7.0, 6.0))  # fmt: skip
    ax.barh(top["camera_id"], top["rate"], color=BLUE, height=0.7)
    for i, (_, row) in enumerate(top.iterrows()):
        ax.annotate(f"{int(row['fp_frames'])}/{int(row['frames'])}", (row["rate"], i),
                    xytext=(3, 0), textcoords="offset points", va="center", fontsize=7,
                    color=INK_2)  # fmt: skip
    ax.grid(axis="y", visible=False)
    _save(fig, args.figures / "m2_fp_by_camera_test.png")
    plt.close(fig)

    fig, ax = _axes(plt, "Boîtes faussement positives par taille, FIgLib test",
                    "Côté de la boîte, √(largeur × hauteur), en pixels (image 1 856 × 1 040)",
                    "Boîtes")  # fmt: skip
    ax.bar(sizes["size_px"], sizes["boxes"], color=BLUE, width=0.7)
    for i, row in sizes.iterrows():
        ax.annotate(f"{row['share']:.0%}", (i, row["boxes"]), ha="center", xytext=(0, 3),
                    textcoords="offset points", fontsize=8, color=INK)  # fmt: skip
    _save(fig, args.figures / "m2_fp_by_size_test.png")
    plt.close(fig)

    report["false_positives"] = {
        "threshold": tau,
        "frames_before_ignition": int(len(fp)),
        "frames_with_fp": int(fp["false_positive"].sum()),
        "fp_boxes": int(sizes["boxes"].sum()),
        "cameras": int(len(cameras)),
        "cameras_without_fp": int((cameras["fp_frames"] == 0).sum()),
        "top5_cameras": cameras.head(5)[["camera_id", "fp_frames", "frames", "rate"]].to_dict(
            "records"
        ),
        "hours_observed": [int(h) for h in hours["hour"]],
        "by_size": sizes.to_dict("records"),
    }
    # 4. Operating points: threshold chosen on val for a target frame recall (2 of 5 rule),
    # expected values on val, measured values on test
    val = load_detections(args.val_detections)
    k, n = int(sel["k"]), int(sel["n"])
    report["operating_points"] = {
        "rule": f"{k} of {n}",
        "chosen_on": str(args.val_detections),
        "points": operating_points(val, frames, k, n, TARGET_RECALLS),
    }

    (args.out / "figlib_analysis.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=float), encoding="utf-8",
        newline="\n",
    )  # fmt: skip
    md = [
        "# Analyse de M2 sur FIgLib test (M4)",
        "",
        f"{report['n_sequences']} séquences, {report['n_frames']} images ; seuils choisis sur val.",
        "",
        "| Règle | τ (val) | Précision | Rappel | Fausses alertes / caméra-jour | Délai médian "
        "(min) | Séquences détectées |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in report["rules"].items():
        op = r["operating_point"]
        md.append(
            f"| {name} | {r['threshold_from_val']:.4f} | {op['precision']:.3f} | "
            f"{op['recall']:.3f} | {op['false_alarms_per_camera_day']:.1f} | "
            f"{op['median_delay_min']:.1f} | {op['detection_rate']:.1%} |"
        )
    f = report["false_positives"]
    md += [
        "",
        f"Faux positifs (boîte ≥ {tau:.4f} avant l'ignition) : {f['frames_with_fp']} images sur "
        f"{f['frames_before_ignition']}, {f['fp_boxes']} boîtes ; {f['cameras_without_fp']} "
        f"caméras sur {f['cameras']} sans aucun faux positif.",
        "",
        "| Côté de la boîte (px) | Boîtes | Part |",
        "|---|---|---|",
        *[f"| {r['size_px']} | {int(r['boxes'])} | {r['share']:.1%} |" for r in f["by_size"]],
    ]
    md += [
        "",
        f"Points de fonctionnement (règle {k} sur {n}, seuil choisi sur val pour un rappel visé) :",
        "",
        "| Rappel visé | τ (val) | Précision val / test | Rappel val / test | FA / caméra-jour "
        "val / test | Délai médian val / test (min) | Séquences détectées val / test |",
        "|---|---|---|---|---|---|---|",
    ]
    for point in report["operating_points"]["points"]:
        if not point["reachable_on_val"]:
            md.append(f"| {point['target_recall']:.2f} | non atteignable sur val | | | | | |")
            continue
        v, t = point["val"], point["test"]
        md.append(
            f"| {point['target_recall']:.2f} | {v['threshold']:.4f} | {v['precision']:.3f} / "
            f"{t['precision']:.3f} | {v['recall']:.3f} / {t['recall']:.3f} | "
            f"{v['false_alarms_per_camera_day']:.1f} / {t['false_alarms_per_camera_day']:.1f} | "
            f"{v['median_delay_min']:.1f} / {t['median_delay_min']:.1f} | "
            f"{v['detection_rate']:.1%} / {t['detection_rate']:.1%} |"
        )
    (args.out / "figlib_analysis.md").write_text("\n".join(md) + "\n", encoding="utf-8",
                                                 newline="\n")  # fmt: skip
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the Windows console defaults to cp1252
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
