"""Paths and detection parameters.

All parameters below are chosen on the 10 development points only
(05_validation/dev_examples.gpkg). The 36 validation points must NOT be
used for tuning — see README.md "Validation".
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "uzspace_ch1_sardoba_flood_pack"
WORK = ROOT / "work"          # intermediate rasters (git-ignored)
OUTPUTS = ROOT / "outputs"    # final deliverables (committed)

CRS = "EPSG:32642"            # WGS 84 / UTM 42N — all areas/lengths computed here
PIXEL_AREA_M2 = 10.0 * 10.0
SAR_NODATA = -9999.0

# --- Input files -----------------------------------------------------------
AOI = DATA / "01_aoi" / "pilot_boundary.gpkg"
PRE_VV = DATA / "02_sar" / "s1a_pre_20200423_vv_db.tif"
PRE_VH = DATA / "02_sar" / "s1a_pre_20200423_vh_db.tif"
POST_VV = DATA / "02_sar" / "s1a_post_20200505_vv_db.tif"
POST_VH = DATA / "02_sar" / "s1a_post_20200505_vh_db.tif"
PERM_WATER = DATA / "03_water" / "permanent_water_mask.tif"
JRC_OCC = DATA / "03_water" / "jrc_gsw_occurrence_2020.tif"
CROPLAND = DATA / "04_exposure" / "cropland_mask_2020.tif"
WORLDCOVER = DATA / "04_exposure" / "worldcover_2020_10m.tif"
ROADS = DATA / "04_exposure" / "osm_roads.gpkg"
DEV_POINTS = DATA / "05_validation" / "dev_examples.gpkg"
VAL_POINTS = DATA / "05_validation" / "validation_points.gpkg"

PRE_DATE = "2020-04-23"
POST_DATE = "2020-05-05"
BREACH_DATE = "2020-05-01"

# --- Detection parameters (initial values; tune on dev points) -------------
SPECKLE_FILTER_SIZE = 5       # median filter window (pixels) applied to dB images
DIFF_VV_THRESHOLD = -3.0      # post - pre VV (dB); directional DECREASE only
POST_VV_THRESHOLD = -15.0     # post VV (dB) must be dark (open-water-like)
USE_VH = True                 # also require VH decrease (reduces wet-soil FPs)
DIFF_VH_THRESHOLD = -3.0
MIN_PATCH_PIXELS = 50         # 50 px * 100 m2 = 0.5 ha minimum flood patch

# --- Ensemble (see methods.py) -------------------------------------------------
N_METHODS = 5
LIKELY_MIN_VOTES = 3          # majority of 5 -> "likely new flood" (chosen on dev points)
POSSIBLE_MIN_VOTES = 1        # any method -> "possible new flood" (high-recall layer)

# WorldCover classes
WC_CROPLAND = 40
WC_BUILTUP = 50
WC_WATER = 80
