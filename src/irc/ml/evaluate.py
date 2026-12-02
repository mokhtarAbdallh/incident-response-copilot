"""Evaluation helpers: time-based split, point metrics, threshold choice, event recall."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    precision_recall_curve,
    precision_recall_fscore_support,
)


def time_split(
    df: pd.DataFrame, train_frac: float = 0.6, val_frac: float = 0.2
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split by TIME, not randomly: train = oldest, then val, then test = newest.

    A random split would put minute 10:01 in test and 10:00 + 10:02 in train. The model
    would effectively "see" the test incident while training, and metrics would lie.
    """
    n = len(df)
    a, b = int(n * train_frac), int(n * (train_frac + val_frac))
    return df.iloc[:a], df.iloc[a:b], df.iloc[b:]


def point_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    p, r, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    return {
        "precision": float(p),
        "recall": float(r),
        "f1": float(f1),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "flagged_rate": float(np.mean(y_pred)),
    }


def pr_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Area under the precision-recall curve (average precision). Threshold-free.
    A random scorer gets ~= the positive rate, so compare against that, not against 0.5."""
    return float(average_precision_score(y_true, scores))


def best_f1_threshold(y_true: np.ndarray, scores: np.ndarray) -> float:
    """The score cut-off with the highest F1. Call this on VALIDATION data only:
    picking it on test data is leakage (you'd be tuning on the exam)."""
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    f1 = 2 * precision * recall / np.clip(precision + recall, 1e-12, None)
    return float(thresholds[int(np.argmax(f1[:-1]))])  # last P/R point has no threshold


def threshold_sweep(
    y_true: np.ndarray,
    scores: np.ndarray,
    flag_rates: tuple[float, ...] = (0.005, 0.01, 0.02, 0.04, 0.06, 0.08, 0.10, 0.15),
) -> list[dict[str, float]]:
    """Metrics if we flagged the top X% highest scores. Shows the precision/recall trade-off."""
    rows = []
    for rate in flag_rates:
        thr = float(np.quantile(scores, 1 - rate))
        rows.append(
            {"flag_rate_target": rate, "threshold": thr}
            | point_metrics(y_true, (scores >= thr).astype(int))
        )
    return rows


def recall_by_type(types: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Point-level recall for each anomaly type ("" = normal rows, skipped)."""
    out = {}
    for t in sorted(set(types) - {""}):
        mask = types == t
        out[t] = float(y_pred[mask].mean())
    return out


def event_recall(event_ids: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of anomaly EVENTS (incidents) with at least one flagged row.

    Why: point recall says "we flagged 40% of anomalous minutes". But an on-call engineer
    cares whether each INCIDENT raised an alert at all. A 3-hour memory leak that gets
    flagged for its last 20 minutes is a caught incident, even though point recall is low.

    Args:
        event_ids: one int per row; -1 = normal row, otherwise the anomaly_id that row
                   belongs to (rows of the same incident share an id).
        y_pred:    one 0/1 per row, same length; 1 = the model flagged this row.

    Returns:
        (#events with any y_pred == 1) / (#distinct events). If there are no events, 0.0.

    Example:
        event_ids = [-1, 0, 0, -1, 1, 1, 1, 2]
        y_pred    = [ 1, 0, 1,  0, 0, 0, 0, 1]
        events 0 and 2 have a flag, event 1 doesn't -> 2/3
        (the flag on the normal row at index 0 is a false positive; it doesn't count here)

    TODO(you): implement. ~5 lines with numpy (np.unique helps). Then run:
        uv run pytest tests/ml/test_evaluate.py -k event_recall
    """
    raise NotImplementedError("TODO(you): Phase 1 exercise, see docstring")
