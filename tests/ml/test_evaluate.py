import numpy as np
import pandas as pd
import pytest

from irc.ml import evaluate as ev
from irc.ml.features import build_features, valid_rows
from irc.ml.generate import generate_metrics
from irc.ml.model import AnomalyModel, anomaly_score, train_isolation_forest


def test_time_split_is_ordered_and_disjoint() -> None:
    df = pd.DataFrame({"t": pd.date_range("2026-01-01", periods=100, freq="min")})
    tr, va, te = ev.time_split(df, 0.6, 0.2)
    assert (len(tr), len(va), len(te)) == (60, 20, 20)
    assert tr.t.max() < va.t.min() and va.t.max() < te.t.min()


def test_accuracy_lies_on_imbalanced_data() -> None:
    y = np.array([0] * 95 + [1] * 5)
    m = ev.point_metrics(y, np.zeros_like(y))  # "always normal"
    assert m["accuracy"] == 0.95 and m["recall"] == 0.0


def test_best_f1_threshold_separates_perfect_scores() -> None:
    y = np.array([0, 0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    thr = ev.best_f1_threshold(y, s)
    assert ev.point_metrics(y, (s >= thr).astype(int))["f1"] == 1.0


def test_recall_by_type() -> None:
    types = np.array(["", "spike", "spike", "drift", "drift"])
    pred = np.array([1, 1, 0, 1, 1])
    assert ev.recall_by_type(types, pred) == {"drift": 1.0, "spike": 0.5}


def test_model_scores_obvious_spike_above_normal() -> None:
    df = generate_metrics(days=7, seed=5)
    f = build_features(df)
    mask = valid_rows(f)
    model = train_isolation_forest(f[mask], n_estimators=50)
    normal = f[mask].median().to_frame().T
    spike = normal.copy()
    spike["cpu_pct__value"], spike["cpu_pct__z60"] = 99.0, 30.0
    assert anomaly_score(model, spike)[0] > anomaly_score(model, normal)[0]


def test_saved_model_roundtrip(tmp_path) -> None:
    df = generate_metrics(days=3, seed=5)
    f = build_features(df)
    X = f[valid_rows(f)]
    m = AnomalyModel(train_isolation_forest(X, n_estimators=10), 0.5, list(X.columns))
    m.save(tmp_path / "m.joblib")
    loaded = AnomalyModel.load(tmp_path / "m.joblib")
    np.testing.assert_allclose(loaded.score(X), m.score(X))


# ---- event_recall: your Phase 1 exercise. These go live once you implement it. ----


def _event_recall(ids, pred) -> float:
    try:
        return ev.event_recall(np.array(ids), np.array(pred))
    except NotImplementedError:
        pytest.skip("TODO(you): implement irc.ml.evaluate.event_recall")


def test_event_recall_docstring_example() -> None:
    assert _event_recall([-1, 0, 0, -1, 1, 1, 1, 2], [1, 0, 1, 0, 0, 0, 0, 1]) == pytest.approx(
        2 / 3
    )


def test_event_recall_false_positives_dont_count() -> None:
    assert _event_recall([-1, -1, 0, 0], [1, 1, 0, 0]) == 0.0


def test_event_recall_all_caught() -> None:
    assert _event_recall([0, 0, 1, 1], [0, 1, 1, 0]) == 1.0


def test_event_recall_no_events() -> None:
    assert _event_recall([-1, -1], [1, 0]) == 0.0
