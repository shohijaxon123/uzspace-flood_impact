"""End-to-end pipeline: 5-method SAR ensemble -> exposure -> validation -> priority list.

Headline ("likely new flood") = pixels flagged by >= LIKELY_MIN_VOTES of 5 methods.
High-recall layer ("possible new flood") = flagged by >= 1 method.

Writes to outputs/:
  summary_metrics.csv, exposed_roads_by_class.csv, validation_results.csv,
  priority_locations.csv, new_flood_extent.gpkg, exposed_roads.gpkg,
  exposed_cropland.tif                                   (required)
  flood_votes.tif, possible_flood_extent.gpkg, method_comparison.csv  (extra)

Run:  python scripts/run_pipeline.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import load_inputs, polygonize, write_mask  # noqa: E402
from flood_impact.exposure import cropland_exposure, road_exposure  # noqa: E402
from flood_impact.methods import run_methods, vote  # noqa: E402
from flood_impact.priority import build_priority  # noqa: E402
from flood_impact.validation import counts_for, load_val_points, validate  # noqa: E402

INDICATIVE_ROADS = "INDICATIVE: current OSM geometry postdates May 2020"


def ha(mask):
    return mask.sum() * C.PIXEL_AREA_M2 / 10_000


def main():
    C.OUTPUTS.mkdir(exist_ok=True)
    C.WORK.mkdir(exist_ok=True)

    print("[1/6] Loading SAR + masks, speckle filter ...")
    sar, perm, aoi, profile = load_inputs()

    print("[2/6] Running 5 detection methods + voting ...")
    masks, th = run_methods(sar, perm, aoi)
    votes = vote(masks)
    likely = votes >= C.LIKELY_MIN_VOTES
    possible = votes >= C.POSSIBLE_MIN_VOTES
    write_mask(votes, profile, C.OUTPUTS / "flood_votes.tif")
    (C.WORK / "thresholds.json").write_text(json.dumps(th, indent=2))
    for k, m in masks.items():
        print(f"      {k:<20} {ha(m):>10,.1f} ha")
    print(f"      likely (>= {C.LIKELY_MIN_VOTES} votes)   {ha(likely):>10,.1f} ha")
    print(f"      possible (>= {C.POSSIBLE_MIN_VOTES} vote)   {ha(possible):>10,.1f} ha")

    polys = polygonize(likely, profile)
    polys.to_file(C.OUTPUTS / "new_flood_extent.gpkg", driver="GPKG")
    poss_polys = polygonize(possible, profile)
    poss_polys.to_file(C.OUTPUTS / "possible_flood_extent.gpkg", driver="GPKG")

    print("[3/6] Exposure (likely flood) ...")
    exp_crop, crop_ha = cropland_exposure(likely)
    write_mask(exp_crop, profile, C.OUTPUTS / "exposed_cropland.tif")
    exp_roads, by_class, drv_km, all_km = road_exposure(polys)
    exp_roads.to_file(C.OUTPUTS / "exposed_roads.gpkg", driver="GPKG")
    by_class.round(3).to_csv(C.OUTPUTS / "exposed_roads_by_class.csv", index=False)
    print(f"      cropland {crop_ha:,.1f} ha | drivable roads {drv_km:.2f} km | all roads {all_km:.2f} km")

    print("[4/6] Validation (36 points, report only) ...")
    val, counts = validate(likely, sar, profile, votes=votes)
    val.to_csv(C.OUTPUTS / "validation_results.csv", index=False)
    print(counts.to_string())

    print("[5/6] Method comparison (reporting only — selection was fixed beforehand) ...")
    pts = load_val_points()
    comp_masks = {**masks,
                  **{f"ensemble_votes>={k}": votes >= k for k in range(1, C.N_METHODS + 1)}}
    rows = []
    for name, m in comp_masks.items():
        _, crop = cropland_exposure(m)
        _, _, dkm, akm = road_exposure(polygonize(m, profile))
        c = counts_for(m, pts, profile)
        tp, fp, fn = c["correctly_detected_flooding"], c["false_positive"], c["missed_flooding"]
        rows.append(dict(
            method=name, flood_ha=round(ha(m), 1), cropland_ha=round(crop, 1),
            drivable_roads_km=round(dkm, 2), all_roads_km=round(akm, 2),
            tp=tp, fp=fp, fn=fn, tn=c["correctly_non_flooded"], uncertain=c["uncertain"],
            sample_recall=round(tp / (tp + fn), 2) if tp + fn else None,
            sample_precision=round(tp / (tp + fp), 2) if tp + fp else None,
            headline=("likely" if name == f"ensemble_votes>={C.LIKELY_MIN_VOTES}"
                      else "possible" if name == f"ensemble_votes>={C.POSSIBLE_MIN_VOTES}" else ""),
        ))
    comp = pd.DataFrame(rows)
    comp.to_csv(C.OUTPUTS / "method_comparison.csv", index=False)
    print(comp.drop(columns=["uncertain"]).to_string(index=False))

    print("[6/6] Priority locations ...")
    prio = build_priority(likely, exp_crop, exp_roads, profile, votes=votes)
    prio.to_csv(C.OUTPUTS / "priority_locations.csv", index=False)
    print(f"      {len(prio)} locations")

    dates = f"S1A pre {C.PRE_DATE} vs post {C.POST_DATE} (breach {C.BREACH_DATE})"
    poss = comp.set_index("method").loc[f"ensemble_votes>={C.POSSIBLE_MIN_VOTES}"]
    summary = pd.DataFrame([
        ("likely_newly_flooded_area", round(ha(likely), 1), "ha",
         f"{dates}; >= {C.LIKELY_MIN_VOTES}/{C.N_METHODS} methods agree; permanent water excluded; "
         f"high-recall 'possible' extent = {poss.flood_ha} ha"),
        ("potentially_exposed_cropland", round(crop_ha, 1), "ha",
         f"Likely flood ∩ ESA WorldCover 2020 class 40 (event-year layer); possible-extent value {poss.cropland_ha} ha"),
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
