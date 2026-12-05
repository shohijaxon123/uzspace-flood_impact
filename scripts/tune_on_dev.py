"""Inspect SAR values at the 10 DEVELOPMENT points and grid-search thresholds.

Uses ONLY 05_validation/dev_examples.gpkg (column `label`).
The 36 validation points are never read here (no-tuning rule).

Run:  python scripts/tune_on_dev.py
"""
import itertools
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import detect_flood, load_inputs, sample_points  # noqa: E402

pd.set_option("display.width", 160)


def main():
    sar, perm, aoi, profile = load_inputs()
    dev = gpd.read_file(C.DEV_POINTS)

    vals = sample_points(dev, {k: sar[k] for k in ("pre_vv", "post_vv", "d_vv", "pre_vh", "post_vh", "d_vh")}, profile)
    print("\n=== SAR values (speckle-filtered dB) at dev points ===")
    print(vals[["point_id", "label", "stratum", "pre_vv", "post_vv", "d_vv", "post_vh", "d_vh"]].round(2).to_string(index=False))

    # Grid search: score = correct flooded + correct non_flooded (uncertain ignored)
    labelled = dev[dev["label"] != "uncertain"]
    grid = itertools.product([-2, -3, -4, -5, -6], [-13, -15, -17, -19], [True, False])
    results = []
    for dvv, pvv, use_vh in grid:
        flood = detect_flood(sar, perm, aoi, dict(diff_vv=dvv, post_vv=pvv, use_vh=use_vh, min_patch=1))
        s = sample_points(labelled, {"f": flood.astype("float32")}, profile)
        pred = s["f"] == 1
        truth = s["label"] == "flooded"
        results.append(dict(diff_vv=dvv, post_vv=pvv, use_vh=use_vh,
                            tp=int((pred & truth).sum()), fp=int((pred & ~truth).sum()),
                            fn=int((~pred & truth).sum()), tn=int((~pred & ~truth).sum()),
                            flood_ha=flood.sum() * C.PIXEL_AREA_M2 / 1e4))
    res = pd.DataFrame(results)
    res["correct"] = res.tp + res.tn
    print("\n=== Threshold grid on dev points (9 labelled; prefer most conservative among ties) ===")
    print(res.sort_values(["correct", "flood_ha"], ascending=[False, True]).to_string(index=False))
    # Ensemble: per-method + per-vote-level scores on dev points
    from flood_impact.methods import run_methods, vote
    masks, th = run_methods(sar, perm, aoi)
    votes = vote(masks)
    print("\n=== Otsu thresholds (dB) ===", {k: round(v, 2) for k, v in th.items()})
    arrays = {k: m.astype("float32") for k, m in masks.items()}
    arrays["votes"] = votes.astype("float32")
    s = sample_points(dev, arrays, profile)
    print("\n=== Per-method flag (1=flood) and votes at dev points ===")
    print(s[["point_id", "label", *masks.keys(), "votes"]].to_string(index=False))
    lab = s[s["label"] != "uncertain"]
    truth = lab["label"] == "flooded"
    rows = []
    for name in [*masks.keys(), *[f"votes>={k}" for k in range(1, len(masks) + 1)]]:
        pred = (lab["votes"] >= int(name[-1])) if name.startswith("votes") else (lab[name] == 1)
        area = (votes >= int(name[-1])).sum() if name.startswith("votes") else masks[name].sum()
        rows.append(dict(method=name, tp=int((pred & truth).sum()), fp=int((pred & ~truth).sum()),
                         fn=int((~pred & truth).sum()), tn=int((~pred & ~truth).sum()),
                         area_ha=round(area * C.PIXEL_AREA_M2 / 1e4, 1)))
    print("\n=== Dev-point scores per method / vote level ===")
    print(pd.DataFrame(rows).to_string(index=False))

    print("\nNOTE: 9 points cannot pin a threshold — also inspect histograms of d_vv "
          "across the AOI and justify the choice physically in README.md.")


if __name__ == "__main__":
    main()
