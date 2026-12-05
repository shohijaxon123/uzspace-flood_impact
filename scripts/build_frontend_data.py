"""Export everything the static frontend needs into frontend/data/.

Run after run_pipeline.py and build_app_assets.py:
    python scripts/build_frontend_data.py

Writes (all relative to frontend/data/):
  meta.json            dates, bounds, thresholds, per-level totals, method comparison
  priority.json        ranked inspection list, road segments grouped per named road
  validation.json      36 validation points (GeoJSON) with results
  aoi.geojson, exposed_roads.geojson
  overlays/*.png       radar + flood-by-agreement overlays (EPSG:4326, same grid)
  pixelinfo.png        R = votes 0-5, G = WorldCover class, B = 255 if permanent water,
                       A = 255 inside AOI — read in the browser for the hover tooltip
  chips/*.png          radar evidence per priority location
  downloads/*          copies of the deliverables in outputs/
"""
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.warp import Resampling

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from flood_impact import config as C  # noqa: E402
from build_app_assets import to_wgs84  # noqa: E402  (same grid + bounds as the overlays)

APP_ASSETS = C.ROOT / "app" / "assets"
APP_OVERLAYS = C.ROOT / "app" / "static" / "overlays"
DST = C.ROOT / "frontend" / "data"

# Design tokens (frontend/css/tokens.css): --agree-1..5 and --permanent-water
AGREE = ["#C9DCEB", "#9EC3DE", "#5E97C6", "#2F6AA8", "#163E73"]
PERMANENT_WATER = "#8FB3C9"


def _rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


DOWNLOADS = ["summary_metrics.csv", "priority_locations.csv", "validation_results.csv",
             "exposed_roads_by_class.csv", "method_comparison.csv", "validation_metrics.csv", "new_flood_extent.gpkg",
             "possible_flood_extent.gpkg", "exposed_roads.gpkg", "exposed_cropland.tif",
             "flood_votes.tif"]


def road_key(label: str) -> tuple[str, str]:
    """'trunk road (Toshkent-Jizzax road)' -> (group key, display title).
    Both carriageway names (A-B / B-A) map to the same key."""
    m = re.match(r"(\w+) road(?: \((.+)\))?$", label)
    cls, name = (m.group(1), m.group(2)) if m else (label, None)
    if name:
        base = name.replace(" road", "")
        parts = [p.strip() for p in base.split("-")]
        title = "–".join(parts) + " road"
        key = "road-" + "-".join(sorted(p.lower() for p in parts))
        return key, f"{title} ({cls})"
    return f"road-{cls}", f"{cls.capitalize()} road"


def build_priority(prio: pd.DataFrame) -> list[dict]:
    groups: dict[str, dict] = {}
    for r in prio.itertuples():
        reason = r.priority_reason
        seg = dict(location_id=r.location_id, rank=int(r.priority_rank), lat=r.lat, lon=r.lon,
                   confidence=r.confidence, chip=f"chips/{r.location_id}.png")
        if r.asset_type == "road":
            label, km = re.match(r"(.+): ([\d.]+) km", reason).groups()
            key, title = road_key(label)
            seg["km"] = float(km)
        elif r.asset_type == "settlement_edge":
            ha = float(re.search(r"\(([\d.]+) ha\)", reason).group(1))
            key, title, seg["ha"] = r.location_id, "Settlement at the flood edge", ha
        else:
            ha = float(re.search(r"([\d.]+) ha", reason).group(1))
            key, title, seg["ha"] = r.location_id, "Flooded field block", ha
        g = groups.setdefault(key, dict(id=key, type=r.asset_type, title=title, segments=[]))
        g["segments"].append(seg)

    out = []
    for g in groups.values():
        segs = sorted(g["segments"], key=lambda s: s["rank"])
        g["segments"] = segs
        g["rank"] = segs[0]["rank"]
        g["lat"], g["lon"] = segs[0]["lat"], segs[0]["lon"]
        conf_order = {"high": 0, "medium": 1, "uncertain": 2}
        g["confidence"] = min((s["confidence"] for s in segs), key=lambda c: conf_order.get(c, 9))
        if g["type"] == "road":
            km = sum(s["km"] for s in segs)
            g["value"], g["unit"] = round(km, 2), "km"
            n = len(segs)
            g["subtitle"] = (f"{n} segments · {km:.2f} km in flood" if n > 1
                             else f"{km:.2f} km in flood")
        elif g["type"] == "settlement_edge":
            g["value"], g["unit"] = segs[0]["ha"], "ha"
            g["subtitle"] = f"{segs[0]['ha']:.1f} ha built-up within 100 m of the flood"
        else:
            g["value"], g["unit"] = segs[0]["ha"], "ha"
            g["subtitle"] = f"{segs[0]['ha']:.0f} ha of contiguous flooded cropland"
        out.append(g)
    return sorted(out, key=lambda g: g["rank"])


def pixelinfo(bounds_ref):
    """Encode votes / land cover / permanent water on the overlay grid."""
    with rasterio.open(C.OUTPUTS / "flood_votes.tif") as src:
        votes = src.read(1).astype("float32")
        profile = src.profile
    with rasterio.open(C.WORLDCOVER) as src:
        wc = src.read(1).astype("float32")
    with rasterio.open(C.PERM_WATER) as src:
        perm = (src.read(1) == 1).astype("float32")
    from flood_impact.detection import aoi_mask
    aoi = aoi_mask(profile).astype("float32")

    v, b = to_wgs84(votes, profile, Resampling.nearest)
    w, _ = to_wgs84(wc, profile, Resampling.nearest)
    p, _ = to_wgs84(perm, profile, Resampling.nearest)
    a, _ = to_wgs84(aoi, profile, Resampling.nearest)
    assert np.allclose(b, bounds_ref), "pixelinfo grid must match overlay bounds"
    rgba = np.zeros((*v.shape, 4), dtype="uint8")
    rgba[..., 0] = np.nan_to_num(v).astype("uint8")
    rgba[..., 1] = np.nan_to_num(w).astype("uint8")
    rgba[..., 2] = np.where(np.nan_to_num(p) == 1, 255, 0)
    rgba[..., 3] = np.where(np.nan_to_num(a) == 1, 255, 0)
    Image.fromarray(rgba, mode="RGBA").save(DST / "pixelinfo.png", optimize=True)

    # Flood overlays in token colours: pixel coloured by its own agreement level,
    # only levels >= threshold shown (layer opacity is applied in the browser).
    vi = np.nan_to_num(v).astype(int)
    inside = np.nan_to_num(a) == 1
    for k in range(1, C.N_METHODS + 1):
        img = np.zeros((*vi.shape, 4), dtype="uint8")
        for lvl in range(k, C.N_METHODS + 1):
            m = (vi == lvl) & inside
            img[m, :3] = _rgb(AGREE[lvl - 1])
            img[m, 3] = 255
        Image.fromarray(img, mode="RGBA").save(DST / "overlays" / f"votes_ge{k}.png", optimize=True)
    img = np.zeros((*vi.shape, 4), dtype="uint8")
    m = (np.nan_to_num(p) == 1) & inside
    img[m, :3] = _rgb(PERMANENT_WATER)
    img[m, 3] = 255
    Image.fromarray(img, mode="RGBA").save(DST / "overlays" / "permanent_water.png", optimize=True)
    return list(v.shape)


def main():
    if DST.exists():
        shutil.rmtree(DST)
    for d in ("overlays", "chips", "downloads"):
        (DST / d).mkdir(parents=True)

    meta_app = json.loads((APP_ASSETS / "meta.json").read_text())
    comp = pd.read_csv(C.OUTPUTS / "method_comparison.csv")
    levels = {}
    for k in range(1, C.N_METHODS + 1):
        r = comp.loc[comp["method"] == f"ensemble_votes>={k}"].iloc[0]
        levels[k] = dict(flood_ha=r.flood_ha, cropland_ha=r.cropland_ha,
                         drivable_km=r.drivable_roads_km, all_km=r.all_roads_km)

    for n in ("pre_vv", "post_vv", "d_vv"):   # radar overlays reused; flood + water redrawn below
        shutil.copy(APP_OVERLAYS / f"{n}.png", DST / "overlays" / f"{n}.png")
    for f in (APP_ASSETS / "chips").glob("*.png"):
        shutil.copy(f, DST / "chips" / f.name)
    for n in ("aoi.geojson", "exposed_roads.geojson"):
        shutil.copy(APP_ASSETS / n, DST / n)
    shutil.copy(APP_ASSETS / "validation_points.geojson", DST / "validation.geojson")
    for f in DOWNLOADS:
        if (C.OUTPUTS / f).exists():
            shutil.copy(C.OUTPUTS / f, DST / "downloads" / f)

    prio = pd.read_csv(C.OUTPUTS / "priority_locations.csv")
    (DST / "priority.json").write_text(json.dumps(build_priority(prio), indent=1))

    shape = pixelinfo(meta_app["bounds"])
    roads_cls = pd.read_csv(C.OUTPUTS / "exposed_roads_by_class.csv")
    meta = dict(
        bounds=meta_app["bounds"], pixel_grid=shape,
        breach_date=C.BREACH_DATE, pre_date=C.PRE_DATE, post_date=C.POST_DATE,
        thresholds=meta_app["thresholds"], fixed=meta_app["fixed"],
        likely_min_votes=C.LIKELY_MIN_VOTES, n_methods=C.N_METHODS,
        levels=levels,
        comparison=json.loads(comp.to_json(orient="records")),
        metrics=(json.loads(pd.read_csv(C.OUTPUTS / "validation_metrics.csv").to_json(orient="records"))
                 if (C.OUTPUTS / "validation_metrics.csv").exists() else []),
        roads_by_class=json.loads(roads_cls.round(3).to_json(orient="records")),
        downloads=[f for f in DOWNLOADS if (DST / "downloads" / f).exists()],
    )
    (DST / "meta.json").write_text(json.dumps(meta, indent=1))
    total = sum(f.stat().st_size for f in DST.rglob("*") if f.is_file()) / 1e6
    print(f"Done: {DST} ({total:.1f} MB)")


if __name__ == "__main__":
    main()
