"""Where metrics-mcp gets its data: the Phase 1 synthetic series, standing in for Prometheus.

Features are computed ONCE for the whole series at start-up. That is safe only because
every feature is causal (trailing windows + shift; see tests/ml/test_features.py leakage
test): the feature value at minute t is the same whether or not minutes > t exist. So
"compute everything, then slice" equals "compute on data up to `end`".

Ground-truth labels (is_anomaly, anomaly_type) are dropped here on purpose: a real metrics
backend has no labels, and an agent that could read them would be cheating.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from irc.ml.features import FEATURE_COLUMNS, build_features
from irc.ml.generate import METRICS, generate_metrics

TRAIN_FRAC = 0.6  # same split as Phase 1: reference stats come from the training period


@dataclass
class MetricsSource:
    frame: pd.DataFrame  # timestamp + METRICS, labels removed
    features: pd.DataFrame = field(init=False)
    _median: pd.Series = field(init=False, repr=False)
    _mad: pd.Series = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.frame = self.frame[["timestamp", *METRICS]].reset_index(drop=True)
        self.features = build_features(self.frame)[FEATURE_COLUMNS]
        train = self.features.iloc[: int(len(self.features) * TRAIN_FRAC)]
        self._median = train.median()
        self._mad = (train - self._median).abs().median().replace(0, np.nan)

    @classmethod
    def synthetic(cls, days: int = 42, seed: int = 42) -> MetricsSource:
        return cls(generate_metrics(days=days, seed=seed))

    @property
    def first(self) -> pd.Timestamp:
        return self.frame["timestamp"].iloc[0]

    @property
    def last(self) -> pd.Timestamp:
        return self.frame["timestamp"].iloc[-1]

    def window_index(self, end: pd.Timestamp | None, minutes: int) -> pd.Index:
        """Row positions of the `minutes` minutes ending at `end` (inclusive)."""
        end = self.last if end is None else end
        if not self.first <= end <= self.last:
            raise ValueError(f"end must be between {self.first} and {self.last}")
        stop = int(self.frame["timestamp"].searchsorted(end, side="right"))
        return pd.RangeIndex(max(0, stop - minutes), stop)

    def suspect_metric(self, row: int) -> str:
        """Heuristic attribution: the metric whose feature is furthest from normal.

        "Furthest" = largest robust z-score |x - median| / MAD versus the training period.
        Isolation Forest itself does not say WHICH feature made a point isolated, so this
        is an explanation for humans, not the model's reasoning.
        """
        dev = ((self.features.iloc[row] - self._median) / self._mad).abs().dropna()
        return "unknown" if dev.empty else str(dev.idxmax()).split("__")[0]
