"""Ranked list of locations to inspect first.

Explainable tier rule (lower tier = inspect first), then size within a tier,
capped per tier (TIER_CAP) so the list mixes asset types:
  Tier 1  road            — main roads (motorway/trunk/primary/secondary) inside flood
  Tier 2  settlement_edge — built-up (WorldCover 50) clusters within 100 m of flood
  Tier 3  cropland        — largest contiguous flooded cropland blocks (>= 5 ha)
  Tier 4  road            — minor drivable roads (tertiary/unclassified/residential/...)

Confidence from ensemble agreement (max votes within 25 m of the location):
  high      all methods agree
  medium    majority agrees
  uncertain settlement edges (radar double-bounce near buildings hides water)
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage

from . import config as C

MAIN_ROADS = {"motorway", "trunk", "primary", "secondary"}
SETTLEMENT_BUFFER_PX = 10        # 100 m around flood
DEDUP_DISTANCE_M = 500           # merge road pieces of same class closer than this
MIN_ROAD_KM = 0.05              # ignore tiny clipped slivers (<50 m)
TIER_CAP = {1: 6, 2: 4, 3: 4, 4: 2}  # max candidates per tier -> diverse list


def _component_centroids(mask: np.ndarray, profile, min_px: int):
    lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return []
    idx = range(1, n + 1)
    sizes = ndimage.sum(mask, lab, index=idx)
    cents = ndimage.center_of_mass(mask, lab, index=idx)
    t = profile["transform"]
    return [(*(t * (c + 0.5, r + 0.5)), s * C.PIXEL_AREA_M2 / 10_000)
            for s, (r, c) in zip(sizes, cents) if s >= min_px]


def _road_candidates(exposed_roads: gpd.GeoDataFrame):
    r = exposed_roads[exposed_roads["is_drivable"].astype(bool)].copy()
    if r.empty:
        return []
    r["base"] = r["highway"].str.replace("_link", "", regex=False)
    r["name"] = r.get("name", pd.Series(index=r.index, dtype=object)).fillna("")
    # explode multi-part clips, then merge nearby pieces of the same class+name
    r = r.explode(index_parts=False)
    r["exposed_km"] = r.geometry.length / 1000
    r["mid"] = r.geometry.interpolate(0.5, normalized=True)
    out = []
    for (base, name), g in r.groupby(["base", "name"]):
        g = g.sort_values("exposed_km", ascending=False)
        taken = []
        for _, row in g.iterrows():
            if any(row["mid"].distance(t["mid"]) < DEDUP_DISTANCE_M for t in taken):
                # attribute length to the nearest kept representative
                nearest = min(taken, key=lambda t: row["mid"].distance(t["mid"]))
                nearest["km"] += row["exposed_km"]
                continue
            taken.append({"mid": row["mid"], "km": row["exposed_km"]})
        for t in taken:
            if t["km"] < MIN_ROAD_KM:
                continue
            label = f"{base} road" + (f" ({name})" if name else "")
            out.append(dict(
                x=t["mid"].x, y=t["mid"].y, asset_type="road",
                tier=1 if base in MAIN_ROADS else 4, size=t["km"],
                priority_reason=f"{label}: {t['km']:.2f} km inside flood footprint",
            ))
    return out


def build_priority(flood, exposed_crop, exposed_roads, profile, votes=None, top_n: int = 15):
    rows = _road_candidates(exposed_roads)

    for x, y, ha in _component_centroids(exposed_crop, profile, min_px=500):
        rows.append(dict(x=x, y=y, asset_type="cropland", tier=3, size=ha,
                         priority_reason=f"contiguous flooded cropland block {ha:.0f} ha"))

    with rasterio.open(C.WORLDCOVER) as src:
        built = src.read(1) == C.WC_BUILTUP
    near = ndimage.binary_dilation(flood, iterations=SETTLEMENT_BUFFER_PX)
    for x, y, ha in _component_centroids(built & near, profile, min_px=20):
        rows.append(dict(x=x, y=y, asset_type="settlement_edge", tier=2, size=ha,
                         priority_reason=f"built-up area ({ha:.1f} ha) within 100 m of flood margin"))

    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).sort_values(["tier", "size"], ascending=[True, False])
    df = df[df.groupby("tier").cumcount() < df["tier"].map(TIER_CAP)]
    df = df.head(top_n).reset_index(drop=True)

    # Confidence = ensemble agreement (votes out of N_METHODS) near the location
    conf = []
    inv = ~profile["transform"]
    for _, row in df.iterrows():
        if row["asset_type"] == "settlement_edge":
            conf.append("uncertain")
            continue
        if votes is None:
            conf.append("medium")
            continue
        c, r = inv * (row["x"], row["y"])
        r, c = int(r), int(c)
        v = int(votes[max(r - 2, 0):r + 3, max(c - 2, 0):c + 3].max())
        conf.append("high" if v >= C.N_METHODS else "medium" if v >= C.LIKELY_MIN_VOTES else "uncertain")
    df["confidence"] = conf

    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.x, df.y), crs=C.CRS).to_crs("EPSG:4326")
    return pd.DataFrame({
        "location_id": [f"FL-{i:03d}" for i in range(1, len(gdf) + 1)],
        "lat": gdf.geometry.y.round(5).values,
        "lon": gdf.geometry.x.round(5).values,
        "asset_type": gdf["asset_type"].values,
        "priority_rank": range(1, len(gdf) + 1),
        "priority_reason": gdf["priority_reason"].values,
        "confidence": gdf["confidence"].values,
        "notes": [
            f"S1A post {C.POST_DATE}; potentially exposed only"
            + ("; built-up double-bounce may hide water" if a == "settlement_edge" else "")
            for a in gdf["asset_type"]
        ],
    })
