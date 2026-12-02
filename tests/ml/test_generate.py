import numpy as np
import pandas as pd

from irc.ml.generate import ANOMALY_TYPES, METRICS, MINUTES_PER_DAY, generate_metrics


def test_shape_and_columns() -> None:
    df = generate_metrics(days=5, seed=1)
    assert len(df) == 5 * MINUTES_PER_DAY
    assert set(METRICS) <= set(df.columns)
    assert df["timestamp"].is_monotonic_increasing
    assert not df[METRICS].isna().any().any()


def test_same_seed_same_data_different_seed_different_data() -> None:
    a, b, c = generate_metrics(3, seed=7), generate_metrics(3, seed=7), generate_metrics(3, seed=8)
    pd.testing.assert_frame_equal(a, b)
    assert not a[METRICS].equals(c[METRICS])


def test_labels_are_consistent() -> None:
    df = generate_metrics(days=14, seed=3)
    anom = df[df["is_anomaly"] == 1]
    normal = df[df["is_anomaly"] == 0]
    assert set(anom["anomaly_type"]) <= set(ANOMALY_TYPES)
    assert (anom["anomaly_id"] >= 0).all()
    assert (normal["anomaly_id"] == -1).all() and (normal["anomaly_type"] == "").all()
    # each event is one contiguous block of rows with a single type
    for _, g in anom.groupby("anomaly_id"):
        assert g.index.to_series().diff().dropna().eq(1).all()
        assert g["anomaly_type"].nunique() == 1


def test_all_three_types_present_and_first_day_clean() -> None:
    df = generate_metrics(days=14, seed=3)
    assert set(df.loc[df.is_anomaly == 1, "anomaly_type"]) == set(ANOMALY_TYPES)
    assert df["is_anomaly"].iloc[:MINUTES_PER_DAY].sum() == 0


def test_flatline_is_really_flat() -> None:
    df = generate_metrics(days=14, seed=3)
    for _, g in df[df.anomaly_type == "flatline"].groupby("anomaly_id"):
        metric = g["anomaly_metric"].iloc[0]
        assert np.ptp(g[metric].to_numpy()) == 0


def test_prevalence_is_imbalanced() -> None:
    rate = generate_metrics(days=42, seed=42)["is_anomaly"].mean()
    assert 0.01 < rate < 0.15  # rare, like real incidents
