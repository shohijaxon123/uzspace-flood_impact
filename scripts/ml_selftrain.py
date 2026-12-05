"""OPTIONAL ML experiment: Random Forest with self-training (pseudo-labels from the rule ensemble).

NOT used for the headline numbers. The 5-method rule ensemble (run_pipeline.py) stays the baseline.

Why self-training: the data pack has no flood/non-flood training map, only 10 development points and
36 check points, far too few to train a model. So we let the rules label the pixels they are surest about:
  * flood    = all 5 methods agree   (votes == 5)
  * not flood = no method fires      (votes == 0)
A Random Forest learns from these pixels which radar features separate water from land, then gives every
pixel a flood probability, including the unclear 1-4 vote pixels.

Honest limits (say these in Q&A):
  * The model learns from our own rules, so it mostly reproduces them. It cannot learn flood types the
    rules never label as flood (for example flooded crops or buildings that turn brighter: double bounce).
  * The 36 check points are used only to report results, never to train or tune.

Needs scikit-learn:  uv pip install scikit-learn
Run:   python scripts/ml_selftrain.py   (after run_pipeline.py)
Then:  python scripts/sample_metrics.py && python scripts/build_frontend_data.py

Writes outputs/ml_rf_flood_probability.tif (0-100 %, 255 = no data) and outputs/ml_rf_comparison.csv.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402
from flood_impact.detection import load_inputs, polygonize, remove_small_patches  # noqa: E402
from flood_impact.exposure import cropland_exposure, road_exposure  # noqa: E402
from flood_impact.validation import counts_for, load_val_points  # noqa: E402

SEED = 42
N_PER_CLASS = 40_000      # training pixels per class
PROB_THRESHOLD = 0.5
FEATURES = ["pre_vv", "post_vv", "d_vv", "pre_vh", "post_vh", "d_vh", "post_vv_minus_vh", "post_vv_std5"]


def ha(mask):
    return mask.sum() * C.PIXEL_AREA_M2 / 10_000


def local_std(a, size=5):
    a = np.nan_to_num(a.astype("float64"))
    m = ndimage.uniform_filter(a, size)
    m2 = ndimage.uniform_filter(a * a, size)
    return np.sqrt(np.clip(m2 - m * m, 0, None)).astype("float32")


def main():
    try:
        from sklearn.ensemble import RandomForestClassifier
    except ImportError:
        sys.exit("scikit-learn is missing. Install it with:  uv pip install scikit-learn")

    t0 = time.time()
    print("[1/5] Loading radar features and ensemble votes ...")
    sar, perm, aoi, profile = load_inputs()
    feats = {k: sar[k] for k in ("pre_vv", "post_vv", "d_vv", "pre_vh", "post_vh", "d_vh")}
    feats["post_vv_minus_vh"] = sar["post_vv"] - sar["post_vh"]
    feats["post_vv_std5"] = local_std(sar["post_vv"])
    with rasterio.open(C.OUTPUTS / "flood_votes.tif") as src:
        votes = src.read(1)

    valid = aoi & ~perm
    for k in FEATURES:
        valid &= np.isfinite(feats[k])
    X_all = np.stack([feats[k][valid] for k in FEATURES], axis=1).astype("float32")
    v = votes[valid]

    print("[2/5] Pseudo-labels: 5/5 votes = flood, 0/5 votes = not flood ...")
    rng = np.random.default_rng(SEED)
    pos = np.flatnonzero(v == C.N_METHODS)
    neg = np.flatnonzero(v == 0)
    pos = rng.choice(pos, min(N_PER_CLASS, pos.size), replace=False)
    neg = rng.choice(neg, min(N_PER_CLASS, neg.size), replace=False)
    idx = np.concatenate([pos, neg])
    y = np.concatenate([np.ones(pos.size), np.zeros(neg.size)])
    print(f"      {pos.size:,} flood + {neg.size:,} non-flood training pixels")

    print("[3/5] Training Random Forest ...")
    rf = RandomForestClassifier(n_estimators=150, max_depth=14, min_samples_leaf=20, n_jobs=-1,
                                oob_score=True, random_state=SEED)
    rf.fit(X_all[idx], y)
    print(f"      out-of-bag agreement with pseudo-labels: {rf.oob_score_:.3f} (expected high: labels are the easy pixels)")
    imp = pd.Series(rf.feature_importances_, index=FEATURES).sort_values(ascending=False)
    print("      feature importance:\n" + "\n".join(f"        {k:<18} {val:.3f}" for k, val in imp.items()))

    print("[4/5] Predicting flood probability for every pixel ...")
    prob_v = np.empty(X_all.shape[0], dtype="float32")
    for s in range(0, X_all.shape[0], 500_000):
        prob_v[s:s + 500_000] = rf.predict_proba(X_all[s:s + 500_000])[:, 1]
    prob = np.full(votes.shape, np.nan, dtype="float32")
    prob[valid] = prob_v
    out = np.where(np.isfinite(prob), np.round(prob * 100), 255).astype("uint8")
    prof = profile.copy()
    prof.update(dtype="uint8", count=1, nodata=255, compress="deflate")
    with rasterio.open(C.OUTPUTS / "ml_rf_flood_probability.tif", "w", **prof) as dst:
        dst.write(out, 1)

    ml = remove_small_patches(np.nan_to_num(prob) >= PROB_THRESHOLD, C.MIN_PATCH_PIXELS)
    likely = votes >= C.LIKELY_MIN_VOTES
    inter, union = (ml & likely).sum(), (ml | likely).sum()
    print(f"      RF flood (p >= {PROB_THRESHOLD}): {ha(ml):,.1f} ha | rule 'likely': {ha(likely):,.1f} ha | "
          f"overlap IoU {inter / union:.3f}")
    for k in range(1, C.N_METHODS):
        zone = valid & (votes == k)
        if zone.any():
            print(f"      pixels with {k}/5 votes: RF calls {(ml & zone).sum() / zone.sum():.0%} of them flood")

    print("[5/5] Exposure + 36-point sample check (report only) ...")
    pts = load_val_points()
    _, crop = cropland_exposure(ml)
    _, _, dkm, akm = road_exposure(polygonize(ml, profile))
    c = counts_for(ml, pts, profile)
    tp, fp, fn = c["correctly_detected_flooding"], c["false_positive"], c["missed_flooding"]
    row = dict(method="ML_random_forest_selftrain", flood_ha=round(ha(ml), 1), cropland_ha=round(crop, 1),
               drivable_roads_km=round(dkm, 2), all_roads_km=round(akm, 2),
               tp=tp, fp=fp, fn=fn, tn=c["correctly_non_flooded"], uncertain=c["uncertain"],
               sample_recall=round(tp / (tp + fn), 2) if tp + fn else None,
               sample_precision=round(tp / (tp + fp), 2) if tp + fp else None,
               headline="experimental", iou_with_likely=round(inter / union, 3),
               oob_pseudo_label_agreement=round(rf.oob_score_, 3))
    pd.DataFrame([row]).to_csv(C.OUTPUTS / "ml_rf_comparison.csv", index=False)
    print(pd.Series(row).to_string())
    print(f"\nDone in {time.time() - t0:.0f} s. Next: python scripts/sample_metrics.py && python scripts/build_frontend_data.py")


if __name__ == "__main__":
    main()
