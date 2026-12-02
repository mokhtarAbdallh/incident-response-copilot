"""Time-window features for anomaly detection.

All features are CAUSAL: the row for minute t only uses data from minutes <= t.
(pandas `rolling` windows are trailing by default; `shift(k)` with k > 0 looks back.)
Never use center=True or negative shifts here: that leaks the future into the past, and
offline metrics would look better than anything you can do in production.

Per metric we build 4 features, each aimed at one anomaly type:
- value          raw level (spikes are often just "very high")
- z60            how unusual is now vs. the previous hour (spikes)
- log_std10      log of volatility over the last 10 min (flatline -> very negative;
                 spike -> large). Why log: see LOG_EPS below.
- season_diff    15-min average now minus the same 15 min yesterday (slow drift)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from irc.ml.generate import METRICS, MINUTES_PER_DAY

WINDOW_SHORT = 10
WINDOW_BASE = 60
WINDOW_SMOOTH = 15
Z_CLIP = 50.0  # Isolation Forest only cares about order; clipping keeps /~0 from exploding
# Isolation Forest splits at a random value uniformly between a feature's min and max.
# Raw std10 spans ~0..40 (spikes), so the tiny 0..1 gap between "frozen" and "normal noise"
# is almost never split -> flatlines were missed (0.7% recall). log() stretches that gap.
# IF is invariant to linear rescaling, NOT to non-linear transforms like this one.
LOG_EPS = 1e-6

FEATURE_COLUMNS = [
    f"{m}__{name}" for m in METRICS for name in ("value", "z60", "log_std10", "season_diff")
]


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return a frame aligned with df.index. The first ~day of rows is NaN (warm-up);
    callers should drop rows where any feature is NaN."""
    out: dict[str, pd.Series] = {}
    for m in METRICS:
        x = df[m].astype(float)
        # shift(1): baseline = the 60 minutes BEFORE now, so a spike doesn't hide itself
        prev_mean = x.rolling(WINDOW_BASE).mean().shift(1)
        prev_std = x.rolling(WINDOW_BASE).std().shift(1).clip(lower=1e-9)
        smooth = x.rolling(WINDOW_SMOOTH).mean()

        out[f"{m}__value"] = x
        out[f"{m}__z60"] = ((x - prev_mean) / prev_std).clip(-Z_CLIP, Z_CLIP)
        out[f"{m}__log_std10"] = np.log(x.rolling(WINDOW_SHORT).std() + LOG_EPS)
        out[f"{m}__season_diff"] = smooth - smooth.shift(MINUTES_PER_DAY)
    feats = pd.DataFrame(out, index=df.index)[FEATURE_COLUMNS]
    return feats.replace([np.inf, -np.inf], np.nan)


def valid_rows(features: pd.DataFrame) -> pd.Series:
    """Boolean mask of rows with every feature defined (i.e. past the warm-up)."""
    return features.notna().all(axis=1)
