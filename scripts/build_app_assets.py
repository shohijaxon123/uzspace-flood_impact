"""Pre-render lightweight web assets for the Streamlit app -> app/assets/.

- PNG overlays in EPSG:4326 (pre VV, post VV, VV change, ensemble votes, permanent water)
- GeoJSON layers (AOI, exposed roads, validation points with results, priority points)
- Evidence chips (pre / post / change / votes) for every priority location
- meta.json (bounds, dates, thresholds)

Run after run_pipeline.py:  python scripts/build_app_assets.py
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import rasterio  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from PIL import Image  # noqa: E402
from rasterio.warp import Resampling, calculate_default_transform, reproject  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import load_inputs  # noqa: E402

ASSETS = C.ROOT / "app" / "assets"
OVERLAYS = C.ROOT / "app" / "static" / "overlays"   # served by Streamlit static serving
DOWNSAMPLE = 2          # 20 m display pixels keep PNGs small
CHIP_HALF_PX = 60       # 1.2 km x 1.2 km evidence chips

VOTE_COLORS = ["#00000000", "#c6dbef", "#9ecae1", "#4292c6", "#2171b5", "#08306b"]


def to_wgs84(arr, profile, resampling):
    """Reproject a 2D array from the UTM grid to EPSG:4326 (downsampled)."""
    src_crs, h, w = profile["crs"], profile["height"], profile["width"]
    left, bottom, right, top = rasterio.transform.array_bounds(h, w, profile["transform"])
    dst_t, dw, dh = calculate_default_transform(src_crs, "EPSG:4326", w, h, left, bottom, right, top)
    dw, dh = dw // DOWNSAMPLE, dh // DOWNSAMPLE
    dst_t = dst_t * dst_t.scale(DOWNSAMPLE, DOWNSAMPLE)
    out = np.full((dh, dw), np.nan, dtype="float32")
    reproject(arr.astype("float32"), out, src_transform=profile["transform"], src_crs=src_crs,
              src_nodata=np.nan, dst_transform=dst_t, dst_crs="EPSG:4326", dst_nodata=np.nan,
              resampling=resampling)
    west, north = dst_t * (0, 0)
    east, south = dst_t * (dw, dh)
    return out, [[south, west], [north, east]]


def save_png(rgba, path, colors=64):
    """Palette-quantized PNG (keeps transparency) — the map embeds images inline."""
    img = Image.fromarray((rgba * 255).astype("uint8"), mode="RGBA")
    img.quantize(colors=colors, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)


def gray(arr, vmin, vmax):
    rgba = plt.get_cmap("gray")(np.clip((arr - vmin) / (vmax - vmin), 0, 1))
    rgba[np.isnan(arr), 3] = 0
    return rgba


def diverging(arr, lim):
    # blue = darker after (decrease, water-like), red = brighter after
    rgba = plt.get_cmap("RdBu_r")(np.clip((arr + lim) / (2 * lim), 0, 1))
    rgba[np.isnan(arr), 3] = 0
    return rgba


def votes_rgba(v):
    cmap = ListedColormap(VOTE_COLORS)
    vi = np.nan_to_num(v, nan=0).astype(int)
    rgba = cmap(vi)
    rgba[vi == 0, 3] = 0
    rgba[vi > 0, 3] = 0.85
    return rgba


def chip(ax, arr, r, c, **kw):
    h = CHIP_HALF_PX
    sub = arr[max(r - h, 0):r + h, max(c - h, 0):c + h]
    ax.imshow(sub, interpolation="nearest", **kw)
    ax.plot(min(h, c), min(h, r), "+", color="yellow", ms=14, mew=2)
    ax.set_xticks([]), ax.set_yticks([])


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "chips").mkdir(exist_ok=True)
    OVERLAYS.mkdir(parents=True, exist_ok=True)

    print("Loading inputs ...")
    sar, perm, aoi, profile = load_inputs()
    with rasterio.open(C.OUTPUTS / "flood_votes.tif") as src:
        votes = src.read(1).astype("float32")
    for a in (sar["pre_vv"], sar["post_vv"], sar["d_vv"]):
        a[~aoi] = np.nan

    print("Rendering overlays ...")
    layers = {
        "pre_vv": (gray, (sar["pre_vv"], -22, -2), Resampling.bilinear),
        "post_vv": (gray, (sar["post_vv"], -22, -2), Resampling.bilinear),
        "d_vv": (diverging, (sar["d_vv"], 8), Resampling.bilinear),
    }
    bounds = None
    for name, (fn, (arr, *args), rs) in layers.items():
        w, bounds = to_wgs84(arr, profile, rs)
        save_png(fn(w, *args), OVERLAYS / f"{name}.png")
    v = np.where(aoi, votes, 0)
    w, _ = to_wgs84(v, profile, Resampling.nearest)
    for k in range(1, C.N_METHODS + 1):   # one overlay per minimum-vote level
        save_png(votes_rgba(np.where(w >= k, w, 0)), OVERLAYS / f"votes_ge{k}.png")
    w, _ = to_wgs84(np.where(aoi & perm, 1, np.nan), profile, Resampling.nearest)
    pw = np.zeros((*w.shape, 4))
    pw[w == 1] = [0.15, 0.15, 0.15, 0.75]
    save_png(pw, OVERLAYS / "permanent_water.png")

    print("Vector layers ...")
    gpd.read_file(C.AOI).to_crs(4326).to_file(ASSETS / "aoi.geojson", driver="GeoJSON")
    roads = gpd.read_file(C.OUTPUTS / "exposed_roads.gpkg").to_crs(4326)
    roads[["highway", "name", "is_drivable", "exposed_km", "geometry"]].to_file(
        ASSETS / "exposed_roads.geojson", driver="GeoJSON")
    val = pd.read_csv(C.OUTPUTS / "validation_results.csv")
    vp = gpd.read_file(C.VAL_POINTS)[["point_id", "geometry"]].to_crs(4326)
    vp.merge(val, on="point_id").to_file(ASSETS / "validation_points.geojson", driver="GeoJSON")

    print("Evidence chips for priority locations ...")
    prio = pd.read_csv(C.OUTPUTS / "priority_locations.csv")
    pts = gpd.GeoDataFrame(prio, geometry=gpd.points_from_xy(prio.lon, prio.lat), crs=4326).to_crs(C.CRS)
    inv = ~profile["transform"]
    vcmap = ListedColormap(VOTE_COLORS[1:])
    for (_, row), g in zip(prio.iterrows(), pts.geometry):
        c, r = (int(x) for x in inv * (g.x, g.y))
        fig, axes = plt.subplots(1, 4, figsize=(12, 3.3))
        chip(axes[0], sar["pre_vv"], r, c, cmap="gray", vmin=-22, vmax=-2)
        axes[0].set_title(f"Before {C.PRE_DATE} (VV)")
        chip(axes[1], sar["post_vv"], r, c, cmap="gray", vmin=-22, vmax=-2)
        axes[1].set_title(f"After {C.POST_DATE} (VV)")
        chip(axes[2], sar["d_vv"], r, c, cmap="RdBu_r", vmin=-8, vmax=8)
        axes[2].set_title("Change after − before (dB)")
        vv = np.where(votes > 0, votes, np.nan)
        chip(axes[3], vv, r, c, cmap=vcmap, vmin=0.5, vmax=5.5)
        axes[3].set_title("Methods agreeing (1–5)")
        fig.suptitle(f"{row.location_id}: {row.priority_reason}", fontsize=10)
        fig.tight_layout()
        fig.savefig(ASSETS / "chips" / f"{row.location_id}.png", dpi=80)
        plt.close(fig)

    th = json.loads((C.WORK / "thresholds.json").read_text())
    meta = dict(bounds=bounds, pre_date=C.PRE_DATE, post_date=C.POST_DATE,
                breach_date=C.BREACH_DATE, thresholds=th,
                fixed=dict(diff_vv=C.DIFF_VV_THRESHOLD, post_vv=C.POST_VV_THRESHOLD,
                           diff_vh=C.DIFF_VH_THRESHOLD, min_patch_ha=C.MIN_PATCH_PIXELS * C.PIXEL_AREA_M2 / 1e4,
                           speckle=C.SPECKLE_FILTER_SIZE),
                likely_min_votes=C.LIKELY_MIN_VOTES, n_methods=C.N_METHODS)
    (ASSETS / "meta.json").write_text(json.dumps(meta, indent=2))
    total = sum(f.stat().st_size for f in ASSETS.rglob("*") if f.is_file()) / 1e6
    print(f"Done: {ASSETS} ({total:.1f} MB)")


if __name__ == "__main__":
    main()
