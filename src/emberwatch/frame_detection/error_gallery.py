"""False-positive gallery on FIgLib (work package 2.7).

A false positive is a box with confidence >= the retained threshold on a frame before ignition
(offset_s < 0). Boxes of one sequence that overlap (IoU >= 0.3 with the best box of a group) are
grouped: the same cloud, glare or haze patch usually comes back over several frames, so a
category can be proposed once per group. Proposed categories come from a separate file and are
marked as proposals; the validated category is left for a human and kept across reruns.
"""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

# M4 taxonomy (same list as frontend/src/constants/dismissReasons.js and the M4 card)
M4_CATEGORIES = (
    "cloud",
    "fog_low_cloud",
    "haze",
    "dust",
    "sun_glare",
    "lens_obstruction",
    "industrial_agricultural_smoke",
    "vehicle_dust",
    "other",
)
PROPOSAL_SOURCE = "proposée par IA, à valider"
LOCAL_TZ = ZoneInfo("America/Los_Angeles")  # HPWREN cameras, Southern California

GALLERY_COLUMNS = (
    "box_id",
    "groupe_id",
    "split",
    "sequence_id",
    "fire_id",
    "camera_id",
    "frame",
    "timestamp_utc",
    "heure_locale",
    "offset_s",
    "x1",
    "y1",
    "x2",
    "y2",
    "largeur",
    "hauteur",
    "cx_rel",
    "cy_rel",
    "score",
    "alerte_persistance",
    "crop",
    "categorie_proposee",
    "note_ia",
    "source_proposition",
    "categorie_validee",
)


def iou(a: Iterable[float], b: Iterable[float]) -> float:
    """Intersection over union of two (x1, y1, x2, y2) boxes."""
    ax1, ay1, ax2, ay2 = list(a)[:4]
    bx1, by1, bx2, by2 = list(b)[:4]
    inter = max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(0.0, min(ay2, by2) - max(ay1, by1))
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union > 0 else 0.0


def local_time(timestamp_utc: str) -> str:
    """ISO UTC timestamp -> local time of the cameras, 'YYYY-MM-DD HH:MM:SS TZ'."""
    ts = pd.Timestamp(timestamp_utc)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.tz_convert(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S %Z")


def false_positive_boxes(
    frames: pd.DataFrame,
    threshold: float,
    split: str,
    width: int,
    height: int,
    alert_column: str = "persistence_score",
    group_iou: float = 0.3,
) -> pd.DataFrame:
    """One row per box with confidence >= threshold on a frame with offset_s < 0.

    `frames` holds the detection cache (boxes as JSON [x1, y1, x2, y2, conf]); the column
    `alert_column` (persistence score of the retained rule) says whether the online alert was on
    at that frame. Groups are built per sequence, best boxes first.
    """
    rows = []
    for seq, group in frames[frames["offset_s"] < 0].groupby("sequence_id", sort=True):
        boxes = []
        for frame in group.itertuples(index=False):
            for i, box in enumerate(json.loads(frame.boxes)):
                if box[4] >= threshold:
                    boxes.append((frame, i, box))
        boxes.sort(key=lambda item: (-item[2][4], item[0].frame, item[1]))
        reps: list[list[float]] = []
        for frame, i, box in boxes:
            g = next((j for j, rep in enumerate(reps) if iou(box, rep) >= group_iou), None)
            if g is None:
                reps.append(box)
                g = len(reps) - 1
            x1, y1, x2, y2, conf = box
            stem = Path(frame.frame).stem
            rows.append(
                {
                    "box_id": f"{split}/{seq}/{stem}/{i}",
                    "groupe_id": f"{split}/{seq}/g{g:02d}",
                    "split": split,
                    "sequence_id": seq,
                    "fire_id": frame.fire_id,
                    "camera_id": frame.camera_id,
                    "frame": frame.frame,
                    "timestamp_utc": frame.timestamp,
                    "heure_locale": local_time(frame.timestamp),
                    "offset_s": int(frame.offset_s),
                    "x1": round(x1, 1),
                    "y1": round(y1, 1),
                    "x2": round(x2, 1),
                    "y2": round(y2, 1),
                    "largeur": round(x2 - x1, 1),
                    "hauteur": round(y2 - y1, 1),
                    "cx_rel": round((x1 + x2) / 2 / width, 3),
                    "cy_rel": round((y1 + y2) / 2 / height, 3),
                    "score": round(conf, 4),
                    "alerte_persistance": bool(getattr(frame, alert_column) >= threshold),
                    "crop": f"crops/{split}/{seq}/{stem}_{i}.jpg",
                }
            )
    out = pd.DataFrame(rows, columns=[c for c in GALLERY_COLUMNS if c not in _HUMAN_COLUMNS])
    return out.sort_values(["split", "sequence_id", "groupe_id", "frame"], ignore_index=True)


_HUMAN_COLUMNS = ("categorie_proposee", "note_ia", "source_proposition", "categorie_validee")


def apply_proposals(boxes: pd.DataFrame, proposals: pd.DataFrame | None) -> pd.DataFrame:
    """Fill categorie_proposee (and note_ia if given) per group from a proposals table."""
    out = boxes.copy()
    out["categorie_proposee"] = ""
    out["note_ia"] = ""
    out["source_proposition"] = ""
    if proposals is not None and len(proposals):
        bad = set(proposals["categorie_proposee"]) - set(M4_CATEGORIES)
        if bad:
            raise ValueError(f"categories outside the M4 taxonomy: {sorted(bad)}")
        mapping = proposals.set_index("groupe_id")["categorie_proposee"]
        out["categorie_proposee"] = out["groupe_id"].map(mapping).fillna("")
        if "note_ia" in proposals:
            notes = proposals.set_index("groupe_id")["note_ia"].fillna("")
            out["note_ia"] = out["groupe_id"].map(notes).fillna("")
        out.loc[out["categorie_proposee"] != "", "source_proposition"] = PROPOSAL_SOURCE
    return out


def keep_validations(boxes: pd.DataFrame, previous: pd.DataFrame | None) -> pd.DataFrame:
    """Carry categorie_validee over from a previous CSV (by box_id), so a rerun never erases it."""
    out = boxes.copy()
    out["categorie_validee"] = ""
    if previous is not None and "categorie_validee" in previous:
        kept = previous.set_index("box_id")["categorie_validee"].fillna("").astype(str)
        out["categorie_validee"] = out["box_id"].map(kept).fillna("")
    return out[list(GALLERY_COLUMNS)]


def crop_box(image: np.ndarray, box: Iterable[float], margin: float = 0.5, min_side: int = 96):
    """Crop around a box with a margin, and draw the box outline (red) on the crop."""
    x1, y1, x2, y2 = (float(v) for v in list(box)[:4])
    h, w = image.shape[:2]
    pad_x = max(margin * (x2 - x1), (min_side - (x2 - x1)) / 2, 0)
    pad_y = max(margin * (y2 - y1), (min_side - (y2 - y1)) / 2, 0)
    cx1, cy1 = max(0, int(x1 - pad_x)), max(0, int(y1 - pad_y))
    cx2, cy2 = min(w, int(np.ceil(x2 + pad_x))), min(h, int(np.ceil(y2 + pad_y)))
    crop = image[cy1:cy2, cx1:cx2].copy()
    bx1, by1 = int(x1) - cx1, int(y1) - cy1
    bx2, by2 = min(crop.shape[1] - 1, int(x2) - cx1), min(crop.shape[0] - 1, int(y2) - cy1)
    red = np.array([255, 0, 0], dtype=crop.dtype)
    crop[by1, bx1 : bx2 + 1] = red
    crop[by2, bx1 : bx2 + 1] = red
    crop[by1 : by2 + 1, bx1] = red
    crop[by1 : by2 + 1, bx2] = red
    return crop


def gallery_html(table: pd.DataFrame, frames_href: str, threshold: float, rule: str) -> str:
    """Static HTML page: one section per split and sequence, one row of crops per group."""
    esc = html.escape
    parts = [
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>",
        "<title>EmberWatch - faux positifs FIgLib</title><style>",
        "body{font-family:system-ui,sans-serif;margin:1rem 2rem;color:#222}",
        "h2{margin-top:2rem;border-bottom:1px solid #ccc}h3{font-size:1rem;margin:1.2rem 0 .3rem}",
        ".g{display:flex;flex-wrap:wrap;gap:.5rem}.c{width:200px;font-size:.75rem}",
        ".c img{max-width:200px;max-height:160px;display:block;border:1px solid #999}",
        ".p{color:#8a5a00}.v{color:#006400;font-weight:600}.meta{color:#555}",
        "</style></head><body>",
        "<h1>Faux positifs de M2 sur FIgLib (avant ignition)</h1>",
        f"<p>Règle retenue : {esc(rule)}, seuil {threshold:.4f}. Une boîte = un recadrage "
        "(boîte en rouge). Les boîtes qui se recouvrent dans une séquence forment un groupe.</p>",
        "<p class='p'>Catégorie proposée : proposée par IA, à valider. "
        "Aucune répartition par catégorie n'est calculée avant validation.</p>",
        f"<p>{len(table)} boîtes, {table['groupe_id'].nunique()} groupes, "
        f"{table['sequence_id'].nunique()} séquences.</p>",
    ]
    for split, by_split in table.groupby("split", sort=False):
        parts.append(f"<h2>{esc(split)} ({len(by_split)} boîtes)</h2>")
        for seq, by_seq in by_split.groupby("sequence_id", sort=True):
            parts.append(f"<h3>{esc(seq)} - caméra {esc(by_seq['camera_id'].iloc[0])}</h3>")
            for gid, rows in by_seq.groupby("groupe_id", sort=True):
                first = rows.iloc[0]
                label = first["categorie_proposee"] or "-"
                validated = first["categorie_validee"]
                parts.append(
                    f"<p><b>{esc(gid)}</b> - {len(rows)} boîte(s) - proposé : "
                    f"<span class='p'>{esc(label)}</span>"
                    + (f" <i>({esc(first['note_ia'])})</i>" if first["note_ia"] else "")
                    + (f" - validé : <span class='v'>{esc(validated)}</span>" if validated else "")
                    + "</p><div class='g'>"
                )
                for row in rows.sort_values("frame").itertuples(index=False):
                    href = f"{frames_href}/{row.sequence_id}/{row.frame}"
                    parts.append(
                        f"<div class='c'><a href='{esc(href)}'><img loading='lazy' "
                        f"src='{esc(row.crop)}' alt='{esc(row.box_id)}'></a>"
                        f"<span class='meta'>{esc(row.heure_locale)}<br>offset {row.offset_s} s"
                        f" - score {row.score:.2f}<br>{row.largeur:.0f}x{row.hauteur:.0f} px"
                        f" - alerte {'oui' if row.alerte_persistance else 'non'}</span></div>"
                    )
                parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)
