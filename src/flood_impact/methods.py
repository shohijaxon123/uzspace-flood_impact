"""Several independent flood-detection rules + per-pixel voting (ensemble).

Each method returns a boolean mask (already restricted to valid AOI pixels,
permanent water removed, small patches removed). The ensemble counts how many
methods flag each pixel:

    votes >= LIKELY_MIN_VOTES  -> "likely new flood"   (headline numbers)
    votes >= 1                 -> "possible new flood" (high-recall search layer)

Votes also act as a per-pixel confidence score (5/5 = all methods agree).

Every rule detects a backscatter DECREASE or a transition to dark water —
never an absolute difference — so reservoir drawdown (which brightens drained
margins) is never counted.
"""
from __future__ import annotations

import numpy as np
from skimage.filters import threshold_otsu

from . import config as C
from .detection import remove_small_patches


def _otsu(arr: np.ndarray, region: np.ndarray) -> float:
    return float(threshold_otsu(arr[region]))


def compute_thresholds(sar: dict, region: np.ndarray) -> dict:
    """Data-driven (Otsu) thresholds, computed over valid AOI land pixels."""
    return {
        "otsu_post_vv": _otsu(sar["post_vv"], region),
        "otsu_d_vv": _otsu(sar["d_vv"], region),
        "otsu_post_vh": _otsu(sar["post_vh"], region),
    }


def run_methods(sar: dict, perm: np.ndarray, aoi: np.ndarray) -> tuple[dict, dict]:
    """Return ({method_name: mask}, thresholds_used)."""
    valid = aoi & ~perm & ~np.isnan(sar["d_vv"]) & ~np.isnan(sar["d_vh"])
    th = compute_thresholds(sar, valid)
    dvv, pvv, prevv = sar["d_vv"], sar["post_vv"], sar["pre_vv"]
    dvh, pvh = sar["d_vh"], sar["post_vh"]

    with np.errstate(invalid="ignore"):
        raw = {
            # 1. Fixed rule, both polarisations (most conservative)
            "M1_rule_vv_vh": (dvv < C.DIFF_VV_THRESHOLD) & (pvv < C.POST_VV_THRESHOLD)
                             & (dvh < C.DIFF_VH_THRESHOLD),
            # 2. Fixed rule, VV only
            "M2_rule_vv": (dvv < C.DIFF_VV_THRESHOLD) & (pvv < C.POST_VV_THRESHOLD),
            # 3. Otsu on change image + Otsu on post image (fully data-driven)
            "M3_otsu_change": (dvv < th["otsu_d_vv"]) & (pvv < th["otsu_post_vv"]),
            # 4. Water-mask differencing: dark (water) after, NOT dark before
            "M4_new_dark_water": (pvv < th["otsu_post_vv"]) & (prevv >= th["otsu_post_vv"]),
            # 5. Cross-pol (VH) only: independent second channel
            "M5_vh_change": (dvh < C.DIFF_VH_THRESHOLD) & (pvh < th["otsu_post_vh"]),
        }
    masks = {k: remove_small_patches(m & valid, C.MIN_PATCH_PIXELS) for k, m in raw.items()}
    return masks, th


def vote(masks: dict) -> np.ndarray:
    return np.sum(np.stack(list(masks.values())), axis=0).astype("uint8")
