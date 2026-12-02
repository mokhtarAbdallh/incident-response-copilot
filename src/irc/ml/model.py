"""Isolation Forest anomaly model.

Idea: build many random trees, each splitting on a random feature at a random value.
Anomalies are "few and different", so they get isolated in FEW splits (short path).
Score = how short the average path is. No labels needed (unsupervised).

Note on `contamination`: in scikit-learn it does NOT change the scores. It only sets
`offset_`, the cut-off `.predict()` uses (it flags that fraction of the TRAINING data).
We choose our own threshold on a validation set instead, so we keep contamination="auto"
and only use `anomaly_score`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from irc.ml.features import FEATURE_COLUMNS


def train_isolation_forest(
    X: pd.DataFrame,
    *,
    n_estimators: int = 200,
    contamination: float | str = "auto",
    random_state: int = 42,
) -> IsolationForest:
    """Fit on features only. Labels are never passed in: training is unsupervised."""
    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        random_state=random_state,
        n_jobs=-1,
    )
    model.fit(X[FEATURE_COLUMNS])
    return model


def anomaly_score(model: IsolationForest, X: pd.DataFrame) -> np.ndarray:
    """Higher = more anomalous. (sklearn's score_samples is the opposite: lower = worse.)"""
    return -model.score_samples(X[FEATURE_COLUMNS])


@dataclass
class AnomalyModel:
    """What gets saved to disk: the forest plus the threshold picked on validation data."""

    forest: IsolationForest
    threshold: float
    feature_columns: list[str]

    def score(self, X: pd.DataFrame) -> np.ndarray:
        return anomaly_score(self.forest, X)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return (self.score(X) >= self.threshold).astype(int)

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: str | Path) -> AnomalyModel:
        return joblib.load(path)
