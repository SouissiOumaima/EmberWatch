"""Tunisia case study (qualitative): day-by-day spread maps from VIIRS 375 m detections.

Inputs (git-ignored): data/raw/tunisia/ from download_tunisia_firms.py and
download_tunisia_context.py. Outputs: figures in reports/tunisia/figures/ and two CSV tables
in reports/tunisia/. No model is run: the weather inputs of the trained models do not exist
for Tunisia, see reports/tunisia/etude_de_cas.md.

Usage:
    python scripts/forecasting/tunisia_case_study.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import LightSource
from matplotlib.lines import Line2D
from matplotlib.ticker import ScalarFormatter
from pyproj import Transformer
from scipy.ndimage import binary_dilation
from sklearn.cluster import DBSCAN


class CommaFormatter(ScalarFormatter):
    """Tick labels with a decimal comma, as in the written report."""

    def __init__(self) -> None:
        super().__init__(useOffset=False)

    def __call__(self, x, pos=None):
        return super().__call__(x, pos).replace(".", ",")


def comma_ticks(*axes) -> None:
    for ax in axes:
        ax.xaxis.set_major_formatter(CommaFormatter())
        ax.yaxis.set_major_formatter(CommaFormatter())


CELL_M = 375.0
CLUSTER_EPS_M = 1500.0  # detections closer than this belong to the same cluster
UTM = "EPSG:32632"  # Tunisia north-west is in UTM zone 32N
TO_UTM = Transformer.from_crs("EPSG:4326", UTM, always_xy=True)

# name: (title, keep box west, south, east, north); drops isolated detections of other fires.
# The largest spatial cluster (all days together) is the fire; the others are "autre foyer".
FIRES = {
    "melloula_tabarka": ("Melloula / Tabarka (Jendouba)", (8.55, 36.85, 9.15, 37.10)),
    "el_krib_siliana": ("El Krib (Siliana)", (8.85, 36.35, 9.15, 36.55)),
}
WORLDCOVER = {
    10: ("Arbres", "#1b7837"), 20: ("Arbustes", "#a6d96a"), 30: ("Prairie", "#fee08b"),
    40: ("Cultures", "#fdae61"), 50: ("Bati", "#d73027"), 60: ("Sol nu", "#bdbdbd"),
    80: ("Eau", "#4575b4"),
}  # fmt: skip


def load_fire(raw: Path, name: str) -> tuple[pd.DataFrame, int]:
    """Detections of one window, with a `cluster` label (0 = main fire) and `is_main`."""
    df = pd.read_csv(raw / f"firms_viirs375_{name}.csv")
    west, south, east, north = FIRES[name][1]
    keep = df.longitude.between(west, east) & df.latitude.between(south, north)
    df = df[keep].copy()
    df["x"], df["y"] = TO_UTM.transform(df.longitude.to_numpy(), df.latitude.to_numpy())
    df["area_km2"] = df.scan * df.track
    raw_labels = DBSCAN(eps=CLUSTER_EPS_M, min_samples=1).fit_predict(df[["x", "y"]].to_numpy())
    # relabel by decreasing size: 0 is the main fire, the others are numbered west to east
    sizes = pd.Series(raw_labels).value_counts()
    main = sizes.index[0]
    others = df.assign(raw=raw_labels).query("raw != @main").groupby("raw").longitude.mean()
    order = {main: 0} | {lab: k + 1 for k, lab in enumerate(others.sort_values().index)}
    df["cluster"] = [order[lab] for lab in raw_labels]
    df["is_main"] = df.cluster == 0
    return df, int((~keep).sum())


def cluster_table(df: pd.DataFrame) -> pd.DataFrame:
    """One row per cluster: size, dates, bounding box and extent in km."""
    rows = []
    for k, g in df.groupby("cluster"):
        rows.append(
            {
                "cluster": k,
                "label": "foyer principal" if k == 0 else f"autre foyer {k}",
                "detections": len(g),
                "dates": ",".join(sorted({d[5:] for d in g.acq_date})),
                "lon_min": round(g.longitude.min(), 3),
                "lon_max": round(g.longitude.max(), 3),
                "lat_min": round(g.latitude.min(), 3),
                "lat_max": round(g.latitude.max(), 3),
                "extent_ew_km": round((g.x.max() - g.x.min()) / 1000, 1),
                "extent_ns_km": round((g.y.max() - g.y.min()) / 1000, 1),
                "frp_mw": round(g.frp.sum()),
            }
        )
    return pd.DataFrame(rows)


def day_cells(df: pd.DataFrame) -> dict[str, set[tuple[int, int]]]:
    """Set of 375 m grid cells holding at least one detection, per UTC date."""
    ij = np.floor(df[["x", "y"]].to_numpy() / CELL_M).astype(int)
    return {
        d: set(map(tuple, ij[(df.acq_date == d).to_numpy()])) for d in sorted(df.acq_date.unique())
    }


def to_mask(cells: set[tuple[int, int]], origin: tuple[int, int], shape: tuple[int, int]):
    mask = np.zeros(shape, bool)
    for i, j in cells:
        mask[j - origin[1], i - origin[0]] = True
    return mask


def daily_table(df: pd.DataFrame) -> pd.DataFrame:
    """Per-date summary and a day-to-day persistence descriptor (consecutive dates only)."""
    cells = day_cells(df)
    all_ij = np.array([c for s in cells.values() for c in s])
    origin = tuple(all_ij.min(axis=0) - 5)
    shape = (int(all_ij[:, 1].max() - origin[1] + 6), int(all_ij[:, 0].max() - origin[0] + 6))
    masks = {d: to_mask(c, origin, shape) for d, c in cells.items()}
    rows = []
    dates = list(masks)
    for k, d in enumerate(dates):
        g = df[df.acq_date == d]
        row = {
            "date": d, "detections": len(g), "cells_375m": int(masks[d].sum()),
            "footprint_km2": round(g.area_km2.sum(), 1), "frp_mw": round(g.frp.sum(), 0),
            "centroid_lat": round(g.latitude.mean(), 3),
            "centroid_lon": round(g.longitude.mean(), 3),
            "extent_ew_km": round((g.x.max() - g.x.min()) / 1000, 1),
            "extent_ns_km": round((g.y.max() - g.y.min()) / 1000, 1),
            "overpass_utc": ",".join(sorted({f"{int(t):04d}"[:2] + "h" for t in g.acq_time})),
        }  # fmt: skip
        nxt = dates[k + 1] if k + 1 < len(dates) else None
        if nxt and (pd.Timestamp(nxt) - pd.Timestamp(d)).days == 1:
            a, b = masks[d], masks[nxt]
            near = binary_dilation(a, iterations=1)  # one cell = about 375 m
            row["next_day"] = nxt
            row["persistence_precision"] = round((a & b).sum() / a.sum(), 2)
            row["persistence_recall"] = round((a & b).sum() / b.sum(), 2)
            row["next_within_1_cell"] = round((b & near).sum() / b.sum(), 2)
            # distance of next-day cells to the previous-day mask, in km
            ij_b = np.argwhere(b)
            ij_a = np.argwhere(a)
            dist = (
                np.sqrt(((ij_b[:, None, :] - ij_a[None, :, :]) ** 2).sum(-1)).min(1) * CELL_M / 1000
            )
            row["next_median_dist_km"] = round(float(np.median(dist)), 1)
            row["next_p90_dist_km"] = round(float(np.percentile(dist, 90)), 1)
        rows.append(row)
    return pd.DataFrame(rows)


def hillshade(raw: Path, name: str):
    with rasterio.open(raw / f"copernicus_dem30_{name}.tif") as src:
        dem = src.read(1).astype(float)
        b = src.bounds
        res = src.res[1] * 111_000  # metres per pixel (latitude)
    ls = LightSource(azdeg=315, altdeg=40)
    return dem, ls.hillshade(dem, vert_exag=2, dx=res, dy=res), (b.left, b.right, b.bottom, b.top)


def draw_background(ax, shade, extent, view):
    ax.imshow(
        shade,
        cmap="gray",
        extent=extent,
        vmin=0,
        vmax=1.3,
        alpha=0.9,
        aspect=1 / np.cos(np.radians(36.8)),
    )
    ax.set_xlim(view[0], view[2])
    ax.set_ylim(view[1], view[3])
    ax.tick_params(labelsize=7)


def data_view(df, margin=0.02):
    return (
        df.longitude.min() - margin,
        df.latitude.min() - margin,
        df.longitude.max() + margin,
        df.latitude.max() + margin,
    )


def scatter_split(ax, g, **kw):
    """Main fire as squares, other clusters as triangles."""
    for is_main, marker, size in ((True, "s", 14), (False, "^", 22)):
        sub = g[g.is_main == is_main]
        if len(sub):
            ax.scatter(sub.longitude, sub.latitude, s=size, marker=marker, **kw)


def legend_handles(with_previous=True, with_others=True):
    handles = [Line2D([], [], marker="s", ls="", color="#d73027", label="ce jour")]
    if with_previous:
        handles.append(Line2D([], [], marker="s", ls="", color="#4575b4", label="jours précédents"))
    if with_others:
        handles.append(
            Line2D([], [], marker="^", ls="", color="#555555", label="autres foyers (triangles)")
        )
    return handles


def daily_figure(df, shade, extent, title, out: Path):
    dates = sorted(df.acq_date.unique())
    view = data_view(df)
    n = len(dates)
    cols = min(n, 3)
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(4.6 * cols, 2.5 * rows + 1.1), squeeze=False)
    seen = df.iloc[0:0]
    for ax, d in zip(axes.ravel(), dates, strict=False):
        g = df[df.acq_date == d]
        draw_background(ax, shade, extent, view)
        if len(seen):
            scatter_split(ax, seen, c="#4575b4")
        scatter_split(ax, g, c="#d73027")
        n_main = int(g.is_main.sum())
        ax.set_title(f"{d}  ({n_main} + {len(g) - n_main} autres)", fontsize=9)
        seen = pd.concat([seen, g])
    for ax in axes.ravel()[n:]:
        ax.axis("off")
    fig.suptitle(
        f"{title} : détections VIIRS 375 m par jour (UTC), foyer principal + autres foyers",
        fontsize=11,
    )
    comma_ticks(*axes.ravel())
    fig.supxlabel("longitude (°E)", fontsize=8, y=0.075)
    fig.supylabel("latitude (°N)", fontsize=8)
    fig.legend(handles=legend_handles(), loc="lower center", ncol=3, fontsize=8)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def cumulative_figure(df, shade, extent, title, out: Path):
    dates = sorted(df.acq_date.unique())
    view = data_view(df)
    aspect = (view[3] - view[1]) / ((view[2] - view[0]) * np.cos(np.radians(36.8)))
    width = 8.0
    fig, ax = plt.subplots(figsize=(width, width * aspect + 1.0))
    draw_background(ax, shade, extent, view)
    cmap = plt.get_cmap("plasma")
    for k, d in enumerate(dates):
        scatter_split(ax, df[df.acq_date == d], color=cmap(k / max(len(dates) - 1, 1)))
    handles = [
        Line2D([], [], marker="s", ls="", color=cmap(k / max(len(dates) - 1, 1)), label=d)
        for k, d in enumerate(dates)
    ]
    handles.append(Line2D([], [], marker="^", ls="", color="#555555", label="autres foyers"))
    ax.legend(handles=handles, fontsize=7, title="date (UTC)", title_fontsize=8, loc="best")
    comma_ticks(ax)
    ax.set_xlabel("longitude (°E)")
    ax.set_ylabel("latitude (°N)")
    ax.set_title(f"{title} : progression sur relief ombré (Copernicus DEM 30 m)", fontsize=10)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def terrain_landcover(raw: Path, name: str, df: pd.DataFrame) -> dict:
    """Elevation, slope and WorldCover class at the detections vs. the window without water.

    The window ("zone") excludes WorldCover class 80 (inland water and sea); otherwise the sea
    adds a spike at 0 m and 0 degrees that has nothing to do with the fire terrain.
    """
    out = {}
    wc_src = rasterio.open(raw / f"worldcover2021_{name}.tif")
    wc = wc_src.read(1)

    def wc_at(lon, lat):
        rows, cols = rasterio.transform.rowcol(wc_src.transform, lon, lat)
        rows = np.clip(rows, 0, wc.shape[0] - 1)
        cols = np.clip(cols, 0, wc.shape[1] - 1)
        return wc[rows, cols]

    with rasterio.open(raw / f"copernicus_dem30_{name}.tif") as src:
        dem = src.read(1).astype(float)
        res = src.res[1] * 111_000
        gy, gx = np.gradient(dem, res)
        slope = np.degrees(np.arctan(np.hypot(gx, gy)))
        pts = list(zip(df.longitude, df.latitude, strict=False))
        rc = [src.index(x, y) for x, y in pts]
        r, c = np.array(rc).T.clip(0, np.array(dem.shape)[:, None] - 1)
        out["elev_fire"], out["slope_fire"] = dem[r, c], slope[r, c]
        sub = (slice(None, None, 4), slice(None, None, 4))
        rows, cols = np.mgrid[0 : dem.shape[0] : 4, 0 : dem.shape[1] : 4]
        lon, lat = rasterio.transform.xy(src.transform, rows.ravel(), cols.ravel())
        land = wc_at(np.array(lon), np.array(lat)) != 80
        out["elev_all"] = dem[sub].ravel()[land]
        out["slope_all"] = slope[sub].ravel()[land]
        out["water_share"] = float(1 - land.mean())
    out["wc_fire"] = np.array([v[0] for v in wc_src.sample(pts)])
    vals, counts = np.unique(wc[::5, ::5], return_counts=True)
    keep = vals != 80
    out["wc_all"] = dict(
        zip(vals[keep].tolist(), (counts[keep] / counts[keep].sum()).tolist(), strict=False)
    )
    wc_src.close()
    return out


def context_figure(info: dict[str, dict], out: Path):
    fig, axes = plt.subplots(len(info), 3, figsize=(13, 3.6 * len(info)), squeeze=False)
    for row, (name, d) in zip(axes, info.items(), strict=False):
        title = FIRES[name][0]
        row[0].hist(d["elev_all"], bins=40, density=True, alpha=0.5, color="#999999", label="zone")
        row[0].hist(
            d["elev_fire"], bins=20, density=True, alpha=0.7, color="#d73027", label="détections"
        )
        row[0].set_xlabel("altitude (m)")
        row[0].set_title(title, fontsize=9)
        row[0].legend(fontsize=7)
        row[1].hist(
            d["slope_all"], bins=40, range=(0, 45), density=True, alpha=0.5, color="#999999"
        )
        row[1].hist(
            d["slope_fire"], bins=20, range=(0, 45), density=True, alpha=0.7, color="#d73027"
        )
        row[1].set_xlabel("pente (°)")
        codes = list(WORLDCOVER)
        fire_frac = [np.mean(d["wc_fire"] == k) for k in codes]
        all_frac = [d["wc_all"].get(k, 0.0) for k in codes]
        x = np.arange(len(codes))
        row[2].bar(x - 0.2, all_frac, 0.4, color="#999999", label="zone (hors eau)")
        row[2].bar(x + 0.2, fire_frac, 0.4, color="#d73027", label="détections")
        row[2].set_xticks(x, [WORLDCOVER[k][0] for k in codes], fontsize=7, rotation=30)
        row[2].set_ylabel("fraction")
        row[2].set_title("ESA WorldCover 2021", fontsize=9)
    comma_ticks(*axes.ravel())
    fig.text(
        0.5,
        0.005,
        "Zone = fenêtre du MNT sans eau ni mer (WorldCover 80). Détections = foyer principal.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw/tunisia"))
    parser.add_argument("--out", type=Path, default=Path("reports/tunisia"))
    args = parser.parse_args()
    fig_dir = args.out / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    tables, cluster_tables, info = [], [], {}
    for name, (title, _) in FIRES.items():
        df, dropped = load_fire(args.raw, name)
        print(f"{name}: {len(df)} detections kept, {dropped} outside the fire area")
        _, shade, extent = hillshade(args.raw, name)
        daily_figure(df, shade, extent, title, fig_dir / f"{name}_jours.png")
        cumulative_figure(df, shade, extent, title, fig_dir / f"{name}_cumul.png")
        clusters = cluster_table(df)
        clusters.insert(0, "fire", name)
        cluster_tables.append(clusters)
        print(clusters.to_string(index=False))
        main_fire = df[df.is_main]
        table = daily_table(main_fire)
        table.insert(0, "fire", name)
        tables.append(table)
        info[name] = terrain_landcover(args.raw, name, main_fire)
        conf = df.confidence.value_counts().to_dict()
        print(f"  confidence {conf}; day/night {df.daynight.value_counts().to_dict()}")
    context_figure(info, fig_dir / "terrain_occupation_sol.png")
    pd.concat(tables).to_csv(args.out / "stats_journalieres.csv", index=False)
    pd.concat(cluster_tables).to_csv(args.out / "foyers.csv", index=False)
    print(pd.concat(tables).to_string())
    for name, d in info.items():
        med = {
            k: round(float(np.median(d[k])), 1)
            for k in ("elev_fire", "slope_fire", "elev_all", "slope_all")
        }
        print(name, "median elevation / slope:", med, "water share:", round(d["water_share"], 2))
        fr = {
            WORLDCOVER.get(k, (str(k),))[0]: round(float(np.mean(d["wc_fire"] == k)), 2)
            for k in np.unique(d["wc_fire"])
        }
        print("  WorldCover at detections:", fr)


if __name__ == "__main__":
    main()
