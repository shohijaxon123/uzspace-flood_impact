"""Precision / recall / F1 / accuracy on the 36-point sample check, with 95 % Wilson intervals.

Reads outputs/method_comparison.csv (counts per method and vote level, written by run_pipeline.py)
and, if present, outputs/ml_rf_comparison.csv (optional ML experiment). Writes
outputs/validation_metrics.csv.

Only the 28 points with a decided reference label count (14 flooded, 14 non-flooded); the 8 uncertain
points are excluded. These are sample statistics for 28 points, NOT area-wide accuracy: the 95 %
intervals are wide on purpose.

Run:  python scripts/sample_metrics.py
"""
import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flood_impact import config as C  # noqa: E402


def wilson(k, n, z=1.96):
    """95 % Wilson score interval for k successes out of n."""
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0.0, c - h), 2), round(min(1.0, c + h), 2))


def metrics_row(r):
    tp, fp, fn, tn = int(r.tp), int(r.fp), int(r.fn), int(r.tn)
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    n = tp + fp + fn + tn
    p_lo, p_hi = wilson(tp, tp + fp)
    r_lo, r_hi = wilson(tp, tp + fn)
    return dict(
        method=r.method, headline=r.get("headline", "") if isinstance(r.get("headline", ""), str) else "",
        tp=tp, fp=fp, fn=fn, tn=tn, n_decided=n,
        precision=round(prec, 3) if prec is not None else None, precision_ci95_low=p_lo, precision_ci95_high=p_hi,
        recall=round(rec, 3) if rec is not None else None, recall_ci95_low=r_lo, recall_ci95_high=r_hi,
        f1=round(f1, 3) if f1 is not None else None,
        accuracy=round((tp + tn) / n, 3) if n else None,
    )


def main():
    comp = pd.read_csv(C.OUTPUTS / "method_comparison.csv").fillna({"headline": ""})
    frames = [comp]
    ml = C.OUTPUTS / "ml_rf_comparison.csv"
    if ml.exists():
        frames.append(pd.read_csv(ml).fillna({"headline": ""}))
    rows = [metrics_row(r) for df in frames for _, r in df.iterrows()]
    out = pd.DataFrame(rows)
    out.to_csv(C.OUTPUTS / "validation_metrics.csv", index=False)
    print(out[["method", "headline", "tp", "fp", "fn", "tn", "precision", "recall", "f1", "accuracy"]].to_string(index=False))


if __name__ == "__main__":
    main()
