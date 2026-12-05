"""36-point diagnostic sample check (self-diagnostic only — never used for tuning)."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from . import config as C
from .detection import sample_points

CATEGORIES = [
    "correctly_detected_flooding",
    "false_positive",
    "missed_flooding",
    "correctly_non_flooded",
    "uncertain",
]


def categorize(label: str, model_flooded: bool) -> str:
    """5 mutually exclusive categories. 'uncertain' depends ONLY on the
    reference label, never on the model output."""
    if label == "uncertain":
        return "uncertain"
    if label == "flooded":
        return "correctly_detected_flooding" if model_flooded else "missed_flooding"
    if label == "non_flooded":
        return "false_positive" if model_flooded else "correctly_non_flooded"
    raise ValueError(f"unexpected suggested_label: {label!r}")


def validate(flood: np.ndarray, sar: dict, profile) -> tuple[pd.DataFrame, pd.Series]:
    pts = gpd.read_file(C.VAL_POINTS)
    arrays = {
        "flood": flood.astype("float32"),
        "d_vv": sar["d_vv"], "post_vv": sar["post_vv"], "d_vh": sar["d_vh"],
    }
    s = sample_points(pts, arrays, profile)
    s["model_output"] = np.where(s["flood"] == 1, "flooded", "non_flooded")
    s["category"] = [categorize(l, m == "flooded")
                     for l, m in zip(s["suggested_label"], s["model_output"])]
    out = s[["point_id", "suggested_label", "model_output", "category",
             "stratum", "d_vv", "post_vv", "d_vh"]].round(2)
    counts = out["category"].value_counts().reindex(CATEGORIES, fill_value=0)
    assert counts.sum() == len(out), "category counts must sum to number of points"
    return out, counts
