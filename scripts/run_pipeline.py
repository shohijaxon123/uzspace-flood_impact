"""End-to-end pipeline: SAR change detection -> exposure -> validation -> priority list.

Writes every required deliverable to outputs/:
  summary_metrics.csv, exposed_roads_by_class.csv, validation_results.csv,
  priority_locations.csv, new_flood_extent.gpkg, exposed_roads.gpkg,
  exposed_cropland.tif
and intermediate rasters to work/.

Run:  python scripts/run_pipeline.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import detect_flood, load_inputs, polygonize, write_mask  # noqa: E402
from flood_impact.exposure import cropland_exposure, road_exposure  # noqa: E402
from flood_impact.priority import build_priority  # noqa: E402
from flood_impact.validation import validate  # noqa: E402

INDICATIVE_ROADS = "INDICATIVE: current OSM geometry postdates May 2020"


def main():
    C.OUTPUTS.mkdir(exist_ok=True)
    C.WORK.mkdir(exist_ok=True)

    print("[1/5] Loading SAR + masks, speckle filter ...")
    sar, perm, aoi, profile = load_inputs()

    print("[2/5] Detecting new flooding ...")
    flood = detect_flood(sar, perm, aoi)
    write_mask(flood, profile, C.WORK / "new_flood_mask.tif")
    flood_ha = flood.sum() * C.PIXEL_AREA_M2 / 10_000
    polys = polygonize(flood, profile)
    polys.to_file(C.OUTPUTS / "new_flood_extent.gpkg", driver="GPKG")
    print(f"      new flood: {flood_ha:,.1f} ha in {len(polys)} patches")

    print("[3/5] Exposure ...")
    exp_crop, crop_ha = cropland_exposure(flood)
    write_mask(exp_crop, profile, C.OUTPUTS / "exposed_cropland.tif")
    exp_roads, by_class, drv_km, all_km = road_exposure(polys)
    exp_roads.to_file(C.OUTPUTS / "exposed_roads.gpkg", driver="GPKG")
    by_class.round(3).to_csv(C.OUTPUTS / "exposed_roads_by_class.csv", index=False)
    print(f"      cropland {crop_ha:,.1f} ha | drivable roads {drv_km:.2f} km | all roads {all_km:.2f} km")

    print("[4/5] Validation (36 points, report only) ...")
    val, counts = validate(flood, sar, profile)
    val.to_csv(C.OUTPUTS / "validation_results.csv", index=False)
    print(counts.to_string())

    print("[5/5] Priority locations ...")
    prio = build_priority(flood, exp_crop, exp_roads, profile, d_vv=sar["d_vv"])
    prio.to_csv(C.OUTPUTS / "priority_locations.csv", index=False)
    print(f"      {len(prio)} locations")

    dates = f"S1A pre {C.PRE_DATE} vs post {C.POST_DATE} (breach {C.BREACH_DATE})"
    summary = pd.DataFrame([
        ("likely_newly_flooded_area", round(flood_ha, 1), "ha",
         f"{dates}; permanent_water_mask==1 excluded; directional VV decrease"),
        ("potentially_exposed_cropland", round(crop_ha, 1), "ha",
         "Flood ∩ ESA WorldCover 2020 class 40 (event-year layer)"),
        ("potentially_exposed_drivable_roads", round(drv_km, 2), "km",
         f"osm_roads is_drivable==True, clipped length; {INDICATIVE_ROADS}"),
        ("potentially_exposed_all_roads", round(all_km, 2), "km",
         f"All highway classes, clipped length; {INDICATIVE_ROADS}"),
        ("diag_correctly_detected_flooding", int(counts["correctly_detected_flooding"]), "count", "Reference=flooded / Map=flooded"),
        ("diag_false_positives", int(counts["false_positive"]), "count", "Reference=non_flooded / Map=flooded"),
        ("diag_missed_flooding", int(counts["missed_flooding"]), "count", "Reference=flooded / Map=non_flooded"),
        ("diag_correctly_non_flooded", int(counts["correctly_non_flooded"]), "count", "Reference=non_flooded / Map=non_flooded"),
        ("diag_uncertain_cases", int(counts["uncertain"]), "count", "Reference label = uncertain"),
    ], columns=["metric", "value", "unit", "notes"])
    summary.to_csv(C.OUTPUTS / "summary_metrics.csv", index=False)
    print("\n" + summary[["metric", "value", "unit"]].to_string(index=False))
    print(f"\nDone. Outputs in {C.OUTPUTS}")


if __name__ == "__main__":
    main()
