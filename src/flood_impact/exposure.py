"""Exposure of cropland and roads to the new-flood extent (EPSG:32642)."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import rasterio

from . import config as C


def cropland_exposure(flood: np.ndarray) -> tuple[np.ndarray, float]:
    """Flood ∩ cropland (WorldCover 2020 class 40). Returns (mask, hectares)."""
    with rasterio.open(C.CROPLAND) as src:
        crop = src.read(1) == 1
    exposed = flood & crop
    return exposed, exposed.sum() * C.PIXEL_AREA_M2 / 10_000


def road_exposure(flood_polys: gpd.GeoDataFrame):
    """Clip roads to flood polygons: only the length INSIDE the flood counts.

    Returns (exposed_roads_gdf, by_class_df, drivable_km, all_km).
    """
    roads = gpd.read_file(C.ROADS).to_crs(C.CRS)
    if flood_polys.empty:
        exposed = roads.iloc[0:0].copy()
    else:
        # Spatial-index prefilter, then clip against the dissolved flood area
        flood_union = flood_polys.geometry.union_all()
        cand = roads[roads.intersects(flood_union)]
        exposed = gpd.clip(cand, flood_union)
        exposed = exposed[~exposed.geometry.is_empty]
    exposed = exposed.copy()
    exposed["exposed_km"] = exposed.geometry.length / 1000

    by_class = (
        exposed.groupby(["highway", "is_drivable"], as_index=False)["exposed_km"].sum()
        .sort_values("exposed_km", ascending=False)
    )
    drivable_km = exposed.loc[exposed["is_drivable"].astype(bool), "exposed_km"].sum()
    all_km = exposed["exposed_km"].sum()
    return exposed, by_class, float(drivable_km), float(all_km)
