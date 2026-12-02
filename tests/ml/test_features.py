import numpy as np
import pandas as pd

from irc.ml.features import FEATURE_COLUMNS, build_features, valid_rows
from irc.ml.generate import METRICS, MINUTES_PER_DAY, generate_metrics


def test_columns_and_warmup() -> None:
    df = generate_metrics(days=3, seed=0)
    f = build_features(df)
    assert list(f.columns) == FEATURE_COLUMNS
    mask = valid_rows(f)
    # warm-up = 1 day (season shift) + smoothing window; after that, everything is defined
    assert not mask.iloc[:MINUTES_PER_DAY].any()
    assert mask.iloc[MINUTES_PER_DAY + 60 :].all()


def test_features_are_causal_no_future_leakage() -> None:
    """Change the data from minute k onward: features before k must not move at all."""
    df = generate_metrics(days=3, seed=0)
    k = 2 * MINUTES_PER_DAY + 300
    tampered = df.copy()
    tampered.loc[k:, METRICS] = tampered.loc[k:, METRICS] * 5 + 123

    before = build_features(df).iloc[:k]
    after = build_features(tampered).iloc[:k]
    pd.testing.assert_frame_equal(before, after)


def test_flatline_gives_very_low_log_std() -> None:
    df = generate_metrics(days=14, seed=3)
    f = build_features(df)
    for _, g in df[df.anomaly_type == "flatline"].groupby("anomaly_id"):
        metric = g["anomaly_metric"].iloc[0]
        inside = g.index[10:]  # after the first 10 min, the whole window is frozen
        if len(inside):
            # frozen window: std ~0 (pandas' online algorithm leaves ~1e-7, not exact 0)
            # -> log is far below normal noise. e^-5 = 150x smaller than typical volatility.
            col = f"{metric}__log_std10"
            normal = f.loc[df.is_anomaly == 0, col].median()
            assert (f.loc[inside, col] < normal - 5).all()


def test_spike_has_large_z() -> None:
    df = generate_metrics(days=14, seed=3)
    f = build_features(df)
    spikes = df[(df.anomaly_type == "spike") & valid_rows(f)]
    first_rows = spikes.groupby("anomaly_id").head(1)
    z = [abs(f.at[i, f"{m}__z60"]) for i, m in first_rows["anomaly_metric"].items()]
    assert np.median(z) > 5
