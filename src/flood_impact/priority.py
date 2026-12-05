"""Ranked list of locations to inspect first (initial heuristic, v0).

Candidate types:
  road            — exposed drivable road pieces, weighted by OSM class importance
  cropland        — largest contiguous flooded cropland blocks
  settlement_edge — built-up (WorldCover 50) clusters touching / near the flood margin
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage

from . import config as C

ROAD_WEIGHT = {
    "motorway": 10, "trunk": 9, "primary": 8, "secondary": 6, "tertiary": 4,
    "unclassified": 2, "residential": 2, "living_street": 1,
}
SETTLEMENT_BUFFER_PX = 10     # 100 m around flood


def _road_weight(h: str) -> float:
    return ROAD_WEIGHT.get(str(h).replace("_link", ""), 0)


def _component_centroids(mask: np.ndarray, profile, min_px: int):
    lab, n = ndimage.label(mask)
    if n == 0:
        return []
    sizes = ndimage.sum(mask, lab, index=range(1, n + 1))
    cents = ndimage.center_of_mass(mask, lab, index=range(1, n + 1))
    t = profile["transform"]
    out = []
    for size, (r, c) in zip(sizes, cents):
        if size >= min_px:
            x, y = t * (c + 0.5, r + 0.5)
            out.append((x, y, size * C.PIXEL_AREA_M2 / 10_000))
    return out


def build_priority(flood, exposed_crop, exposed_roads, profile, top_n: int = 15):
    rows = []

    # 1. Roads — one candidate per exposed drivable piece
    r = exposed_roads[exposed_roads["is_drivable"].astype(bool)].copy()
    if not r.empty:
        r["w"] = r["highway"].map(_road_weight)
        r["score"] = r["w"] * (1 + r["exposed_km"])
        for _, row in r.sort_values("score", ascending=False).head(top_n).iterrows():
            p = row.geometry.interpolate(0.5, normalized=True)
            name = row.get("name") if "name" in r.columns else None
            rows.append(dict(
                x=p.x, y=p.y, asset_type="road", score=row["score"],
                priority_reason=(f"{row['highway']} road{f' ({name})' if isinstance(name, str) and name else ''}"
                                 f": {row['exposed_km']:.2f} km inside flood footprint"),
            ))

    # 2. Largest flooded cropland blocks (>= 5 ha)
    for x, y, ha in _component_centroids(exposed_crop, profile, min_px=500):
        rows.append(dict(x=x, y=y, asset_type="cropland", score=ha / 10,
                         priority_reason=f"contiguous flooded cropland block {ha:.0f} ha"))

    # 3. Settlement edges: built-up within 100 m of flood
    with rasterio.open(C.WORLDCOVER) as src:
        built = src.read(1) == C.WC_BUILTUP
    near = ndimage.binary_dilation(flood, iterations=SETTLEMENT_BUFFER_PX)
    for x, y, ha in _component_centroids(built & near, profile, min_px=20):
        rows.append(dict(x=x, y=y, asset_type="settlement_edge", score=5 + ha * 2,
                         priority_reason=f"built-up area ({ha:.1f} ha) within 100 m of flood margin"))

    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).sort_values("score", ascending=False).head(top_n)
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.x, df.y), crs=C.CRS).to_crs("EPSG:4326")
    out = pd.DataFrame({
        "location_id": [f"FL-{i:03d}" for i in range(1, len(gdf) + 1)],
        "lat": gdf.geometry.y.round(5).values,
        "lon": gdf.geometry.x.round(5).values,
        "asset_type": gdf["asset_type"].values,
        "priority_rank": range(1, len(gdf) + 1),
        "priority_reason": gdf["priority_reason"].values,
        "confidence": "medium",   # TODO: derive from SAR margin to thresholds
        "notes": f"S1A post {C.POST_DATE}; potentially exposed only",
    })
    return out
