"""Extra evidence around the headline map (does not change any headline number).

Writes to outputs/:
  flood_landcover.csv            likely and possible flood area per ESA WorldCover 2020 class
  error_analysis.csv             the 36 points with Sentinel-2 MNDWI next to our radar values
  run_provenance.json            scene IDs, dates, CRS, every parameter and threshold, software versions
  field_verification_pack.geojson  the priority locations as field tasks, with fields to record a
                                 Galileo-based position (HAS-corrected, OSNMA-authenticated where the
                                 receiver supports it) and the observation

Also prints how much of the likely flood was already dark before the breach (pre VV < -15 dB).

Run (after run_pipeline.py):  python scripts/extra_analysis.py
"""
import json
import platform
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import load_inputs, read_band  # noqa: E402

WC_NAMES = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up",
            60: "Bare / sparse vegetation", 80: "Permanent water", 90: "Herbaceous wetland"}
SCENES = {"pre": "S1A_IW_GRDH_1SDV_20200423T012955_20200423T013020_032248_03BAF3_rtc",
          "post": "S1A_IW_GRDH_1SDV_20200505T012956_20200505T013021_032423_03C11E_rtc"}


def ha(n):
    return round(float(n) * C.PIXEL_AREA_M2 / 10_000, 1)


def main():
    with rasterio.open(C.OUTPUTS / "flood_votes.tif") as src:
        votes = src.read(1)
    likely, possible = votes >= C.LIKELY_MIN_VOTES, votes >= C.POSSIBLE_MIN_VOTES
    with rasterio.open(C.WORLDCOVER) as src:
        wc = src.read(1)

    # 1. land cover inside the flood
    rows = []
    for cls in sorted(set(np.unique(wc[possible])) | set(np.unique(wc[likely]))):
        rows.append(dict(worldcover_class=int(cls), name=WC_NAMES.get(int(cls), "other"),
                         likely_ha=ha((likely & (wc == cls)).sum()),
                         possible_ha=ha((possible & (wc == cls)).sum())))
    lc = pd.DataFrame(rows).sort_values("likely_ha", ascending=False)
    lc["likely_share_pct"] = (lc.likely_ha / lc.likely_ha.sum() * 100).round(1)
    lc.to_csv(C.OUTPUTS / "flood_landcover.csv", index=False)
    print("Land cover inside likely flood:\n" + lc.to_string(index=False))

    # 2. already dark before the breach (possible pre-existing water or smooth soil)
    sar, perm, aoi, profile = load_inputs()
    raw_pre, _ = read_band(C.PRE_VV)
    with np.errstate(invalid="ignore"):
        dark_f = likely & (sar["pre_vv"] < C.POST_VV_THRESHOLD)
        dark_r = likely & (raw_pre < C.POST_VV_THRESHOLD)
    print(f"\nLikely flood already dark before (pre VV < {C.POST_VV_THRESHOLD} dB): "
          f"{ha(dark_f.sum())} ha filtered ({dark_f.sum() / likely.sum():.1%}), "
          f"{ha(dark_r.sum())} ha unfiltered ({dark_r.sum() / likely.sum():.1%})")

    # 3. error analysis: radar values + optical MNDWI per validation point
    val = pd.read_csv(C.OUTPUTS / "validation_results.csv")
    pts = gpd.read_file(C.VAL_POINTS)[["point_id", "s2_pre_mndwi", "s2_post_mndwi", "worldcover_class"]]
    ea = val.merge(pts, on="point_id", how="left")
    ea.to_csv(C.OUTPUTS / "error_analysis.csv", index=False)
    det = ea[ea.category == "correctly_detected_flooding"].s2_post_mndwi
    mis = ea[ea.category == "missed_flooding"]
    print(f"\nPost-event MNDWI: detected {det.min():.2f}-{det.max():.2f}, missed "
          + ", ".join(f"{r.point_id} {r.s2_post_mndwi:.2f}" for r in mis.itertuples()))

    # 4. provenance
    th = json.loads((C.WORK / "thresholds.json").read_text()) if (C.WORK / "thresholds.json").exists() else {}
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=C.ROOT, capture_output=True,
                                text=True).stdout.strip()
    except OSError:
        commit = ""
    import geopandas, rasterio as rio, scipy, skimage  # noqa: E401
    prov = dict(
        event="Sardoba Dam breach, Syrdarya Region, Uzbekistan", breach_date=C.BREACH_DATE,
        sensor="Sentinel-1A IW GRD, gamma0 RTC, dB, relative orbit 151 descending, VV+VH, 10 m",
        scenes=dict(pre=dict(date=C.PRE_DATE, id=SCENES["pre"]), post=dict(date=C.POST_DATE, id=SCENES["post"])),
        crs=C.CRS, pixel_area_m2=C.PIXEL_AREA_M2,
        parameters=dict(speckle_filter="median", speckle_window_px=C.SPECKLE_FILTER_SIZE,
                        diff_vv_db=C.DIFF_VV_THRESHOLD, diff_vh_db=C.DIFF_VH_THRESHOLD,
                        post_vv_db=C.POST_VV_THRESHOLD, min_patch_px=C.MIN_PATCH_PIXELS,
                        n_methods=C.N_METHODS, likely_min_votes=C.LIKELY_MIN_VOTES,
                        possible_min_votes=C.POSSIBLE_MIN_VOTES),
        otsu_thresholds_db={k: round(v, 2) for k, v in th.items()},
        inputs={k: str(getattr(C, k).relative_to(C.ROOT)) for k in
                ("PRE_VV", "PRE_VH", "POST_VV", "POST_VH", "PERM_WATER", "CROPLAND", "WORLDCOVER", "ROADS",
                 "DEV_POINTS", "VAL_POINTS")},
        tuning="thresholds chosen on the 10 development points only; the 36 validation points never used for tuning",
        software=dict(python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                      rasterio=rio.__version__, geopandas=geopandas.__version__, scipy=scipy.__version__,
                      scikit_image=skimage.__version__),
        git_commit=commit, deterministic=True,
    )
    (C.OUTPUTS / "run_provenance.json").write_text(json.dumps(prov, indent=2))

    # 5. field verification pack (Galileo)
    pr = pd.read_csv(C.OUTPUTS / "priority_locations.csv")
    fp = gpd.GeoDataFrame(pr, geometry=gpd.points_from_xy(pr.lon, pr.lat), crs="EPSG:4326")
    fp["task"] = "Visit, photograph and record whether standing water or flood damage is present"
    for col in ("observed_water", "water_depth_cm", "access_possible", "photo_ids", "observer",
                "observed_at_utc", "position_lat", "position_lon", "position_accuracy_m",
                "gnss_constellations", "galileo_has_used", "galileo_osnma_authenticated", "remarks"):
        fp[col] = None
    fp.to_file(C.OUTPUTS / "field_verification_pack.geojson", driver="GeoJSON")
    print(f"\nWrote flood_landcover.csv, error_analysis.csv, run_provenance.json, "
          f"field_verification_pack.geojson ({len(fp)} tasks)")


if __name__ == "__main__":
    main()
