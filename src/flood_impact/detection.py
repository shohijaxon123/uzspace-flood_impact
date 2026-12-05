"""SAR change detection: pre/post Sentinel-1 backscatter decrease -> new flood mask."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import rasterio
from rasterio import features
from scipy import ndimage
from skimage import morphology

from . import config as C


def read_band(path):
    """Read band 1 as float32 with NoData -> NaN. Returns (array, profile)."""
    with rasterio.open(path) as src:
        arr = src.read(1).astype("float32")
        profile = src.profile
        nodata = src.nodata
    if nodata is not None:
        arr[arr == nodata] = np.nan
    return arr, profile


def aoi_mask(profile) -> np.ndarray:
    """Boolean mask, True inside the pilot boundary."""
    aoi = gpd.read_file(C.AOI).to_crs(C.CRS)
    return features.geometry_mask(
        aoi.geometry, out_shape=(profile["height"], profile["width"]),
        transform=profile["transform"], invert=True,
    )


def speckle_filter(db: np.ndarray, size: int) -> np.ndarray:
    """Median filter in dB space. NaNs are filled with the image median for
    filtering only and restored afterwards."""
    if size <= 1:
        return db
    nan = np.isnan(db)
    filled = np.where(nan, np.nanmedian(db), db)
    out = ndimage.median_filter(filled, size=size)
    out[nan] = np.nan
    return out


def load_inputs():
    """Load and speckle-filter all SAR bands plus masks on the common grid."""
    pre_vv, profile = read_band(C.PRE_VV)
    post_vv, _ = read_band(C.POST_VV)
    pre_vh, _ = read_band(C.PRE_VH)
    post_vh, _ = read_band(C.POST_VH)
    with rasterio.open(C.PERM_WATER) as src:
        perm = src.read(1) == 1

    k = C.SPECKLE_FILTER_SIZE
    sar = {
        "pre_vv": speckle_filter(pre_vv, k),
        "post_vv": speckle_filter(post_vv, k),
        "pre_vh": speckle_filter(pre_vh, k),
        "post_vh": speckle_filter(post_vh, k),
    }
    sar["d_vv"] = sar["post_vv"] - sar["pre_vv"]
    sar["d_vh"] = sar["post_vh"] - sar["pre_vh"]
    return sar, perm, aoi_mask(profile), profile


def detect_flood(sar, perm, aoi, params=None) -> np.ndarray:
    """Return boolean new-flood mask.

    Rule (directional decrease, never absolute difference — so reservoir
    drawdown, which INCREASES backscatter on drained margins, is not flood):
        d_vv < DIFF_VV_THRESHOLD  and  post_vv < POST_VV_THRESHOLD
        [and d_vh < DIFF_VH_THRESHOLD]
        and not permanent water, inside AOI, valid data,
        then remove patches smaller than MIN_PATCH_PIXELS.
    """
    p = {
        "diff_vv": C.DIFF_VV_THRESHOLD, "post_vv": C.POST_VV_THRESHOLD,
        "use_vh": C.USE_VH, "diff_vh": C.DIFF_VH_THRESHOLD,
        "min_patch": C.MIN_PATCH_PIXELS,
    }
    p.update(params or {})

    valid = ~np.isnan(sar["d_vv"]) & ~np.isnan(sar["post_vv"])
    with np.errstate(invalid="ignore"):
        flood = (sar["d_vv"] < p["diff_vv"]) & (sar["post_vv"] < p["post_vv"])
        if p["use_vh"]:
            flood &= sar["d_vh"] < p["diff_vh"]
    flood &= valid & aoi & ~perm

    if p["min_patch"] > 1:
        flood = remove_small_patches(flood, p["min_patch"])
    return flood


def remove_small_patches(mask: np.ndarray, min_pixels: int) -> np.ndarray:
    """Keep connected patches with >= min_pixels (8-connectivity)."""
    try:  # scikit-image >= 0.26: max_size removes objects <= value
        return morphology.remove_small_objects(mask, max_size=min_pixels - 1, connectivity=2)
    except TypeError:  # older scikit-image
        return morphology.remove_small_objects(mask, min_size=min_pixels, connectivity=2)


def write_mask(mask: np.ndarray, profile, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prof = profile.copy()
    prof.update(dtype="uint8", count=1, nodata=255, compress="deflate")
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(mask.astype("uint8"), 1)


def polygonize(mask: np.ndarray, profile) -> gpd.GeoDataFrame:
    """Vectorize True pixels to polygons (EPSG:32642) with area_ha."""
    geoms = [
        {"type": g["type"], "coordinates": g["coordinates"]}
        for g, v in features.shapes(mask.astype("uint8"), mask=mask,
                                    transform=profile["transform"])
        if v == 1
    ]
    from shapely.geometry import shape
    gdf = gpd.GeoDataFrame(geometry=[shape(g) for g in geoms], crs=C.CRS)
    gdf["area_ha"] = gdf.area / 10_000
    gdf.insert(0, "patch_id", range(1, len(gdf) + 1))
    return gdf


def sample_points(points: gpd.GeoDataFrame, arrays: dict, profile) -> gpd.GeoDataFrame:
    """Add a column per array with the pixel value at each point."""
    pts = points.to_crs(C.CRS).copy()
    inv = ~profile["transform"]
    cols, rows = inv * (pts.geometry.x.values, pts.geometry.y.values)
    rows = np.floor(rows).astype(int)
    cols = np.floor(cols).astype(int)
    h, w = profile["height"], profile["width"]
    inside = (rows >= 0) & (rows < h) & (cols >= 0) & (cols < w)
    for name, arr in arrays.items():
        vals = np.full(len(pts), np.nan, dtype="float64")
        vals[inside] = arr[rows[inside], cols[inside]]
        pts[name] = vals
    return pts
