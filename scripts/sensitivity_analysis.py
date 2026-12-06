"""One-at-a-time sensitivity analysis around the baseline parameters.

Changes ONE parameter at a time, re-runs the 5-method ensemble and reports how the headline numbers
(likely flood = >= 3 of 5 votes) and the 36-point sample counts move. The headline numbers in
summary_metrics.csv are NOT replaced; this only shows how much they depend on each choice.

Parameters varied:
  drop_db      fixed change threshold for VV and VH (M1, M2, M5)   baseline -3.0 dB
  post_vv_db   fixed open-water limit for VV after (M1, M2)          baseline -15.0 dB
  speckle_px   median filter window                                  baseline 5
  min_patch_px minimum flood patch (8-connected)                     baseline 50 (0.5 ha)
The Otsu thresholds (M3, M4, M5) are recomputed from the image in every run, without labels.

Run (after run_pipeline.py):  python scripts/sensitivity_analysis.py   (~3-5 min)
Writes outputs/sensitivity_analysis.csv
"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import load_inputs, polygonize  # noqa: E402
from flood_impact.exposure import cropland_exposure, road_exposure  # noqa: E402
from flood_impact.methods import run_methods, vote  # noqa: E402
from flood_impact.validation import counts_for, load_val_points  # noqa: E402

BASE = dict(drop_db=C.DIFF_VV_THRESHOLD, post_vv_db=C.POST_VV_THRESHOLD,
            speckle_px=C.SPECKLE_FILTER_SIZE, min_patch_px=C.MIN_PATCH_PIXELS)
VARIANTS = [("baseline", None)] + [
    ("drop_db", v) for v in (-2.5, -3.5, -4.0)] + [
    ("post_vv_db", v) for v in (-14.0, -16.0)] + [
    ("speckle_px", v) for v in (3, 7)] + [
    ("min_patch_px", v) for v in (25, 100)]


def ha(mask):
    return mask.sum() * C.PIXEL_AREA_M2 / 10_000


def apply(p):
    C.DIFF_VV_THRESHOLD = C.DIFF_VH_THRESHOLD = p["drop_db"]
    C.POST_VV_THRESHOLD = p["post_vv_db"]
    C.SPECKLE_FILTER_SIZE = p["speckle_px"]
    C.MIN_PATCH_PIXELS = p["min_patch_px"]


def main():
    t0 = time.time()
    pts = load_val_points()
    cache = {}
    rows = []
    for name, value in VARIANTS:
        p = dict(BASE)
        if name != "baseline":
            p[name] = value
        apply(p)
        if p["speckle_px"] not in cache:
            cache[p["speckle_px"]] = load_inputs()
        sar, perm, aoi, profile = cache[p["speckle_px"]]
        masks, _ = run_methods(sar, perm, aoi)
        votes = vote(masks)
        likely, possible = votes >= C.LIKELY_MIN_VOTES, votes >= C.POSSIBLE_MIN_VOTES
        _, crop = cropland_exposure(likely)
        _, _, dkm, akm = road_exposure(polygonize(likely, profile))
        c = counts_for(likely, pts, profile)
        rows.append(dict(
            parameter=name, value=p[name] if name != "baseline" else "", likely_ha=round(ha(likely), 1),
            possible_ha=round(ha(possible), 1), cropland_ha=round(crop, 1),
            drivable_km=round(dkm, 2), all_roads_km=round(akm, 2),
            tp=int(c["correctly_detected_flooding"]), fp=int(c["false_positive"]),
            fn=int(c["missed_flooding"]), tn=int(c["correctly_non_flooded"])))
        print(f"  {name:<12} {str(rows[-1]['value']):>6}  likely {rows[-1]['likely_ha']:>9,.1f} ha  "
              f"sample {rows[-1]['tp']}/{rows[-1]['fp']}/{rows[-1]['fn']}/{rows[-1]['tn']}")
    apply(BASE)
    df = pd.DataFrame(rows)
    base = df.loc[0, "likely_ha"]
    df["delta_likely_pct"] = ((df["likely_ha"] - base) / base * 100).round(1)
    df.to_csv(C.OUTPUTS / "sensitivity_analysis.csv", index=False)
    print(f"\nRange of likely flood area: {df.likely_ha.min():,.0f} to {df.likely_ha.max():,.0f} ha "
          f"({df.delta_likely_pct.min():+.1f} % to {df.delta_likely_pct.max():+.1f} %). Done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
