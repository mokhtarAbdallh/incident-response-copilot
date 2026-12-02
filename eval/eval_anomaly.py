"""Phase 1 evaluation: Isolation Forest on synthetic metrics.

Reproduce:  make eval     (or: uv run python eval/eval_anomaly.py)
Writes:     eval/anomaly_report.md, models/anomaly_iforest.joblib

Protocol (no leakage):
  1. generate 42 days of labeled data (seeded)
  2. causal features; drop the warm-up day
  3. time split 60/20/20 -> train / val / test (oldest -> newest)
  4. fit Isolation Forest on TRAIN features only (unsupervised, no labels)
  5. pick the threshold that maximises F1 on VAL
  6. report everything on TEST with that fixed threshold
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from irc.ml import evaluate as ev
from irc.ml.features import FEATURE_COLUMNS, build_features, valid_rows
from irc.ml.generate import METRICS, generate_metrics
from irc.ml.model import AnomalyModel, anomaly_score, train_isolation_forest

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "eval" / "anomaly_report.md"
MODEL_PATH = ROOT / "models" / "anomaly_iforest.joblib"
DAYS, MAIN_SEED, EXTRA_SEEDS = 42, 42, (1, 2, 3, 4)
Z_RULE = 3.0


def run(seed: int) -> dict:
    df = generate_metrics(days=DAYS, seed=seed)
    feats = build_features(df)
    mask = valid_rows(feats)
    data, X = df[mask], feats[mask]
    (d_tr, d_va, d_te), (X_tr, X_va, X_te) = ev.time_split(data), ev.time_split(X)

    forest = train_isolation_forest(X_tr, random_state=seed)
    s_va, s_te = anomaly_score(forest, X_va), anomaly_score(forest, X_te)
    y_va, y_te = d_va.is_anomaly.to_numpy(), d_te.is_anomaly.to_numpy()

    thr = ev.best_f1_threshold(y_va, s_va)
    pred = (s_te >= thr).astype(int)

    # Baseline: classic static rule "any metric > 3 sigma from its last hour"
    z = X_te[[f"{m}__z60" for m in METRICS]].abs()
    rule_pred = (z > Z_RULE).any(axis=1).astype(int).to_numpy()
    # What sklearn's own .predict() does with contamination="auto"
    sk_pred = (forest.predict(X_te[FEATURE_COLUMNS]) == -1).astype(int)

    try:
        ev_recall = ev.event_recall(d_te.anomaly_id.to_numpy(), pred)
        ev_recall_rule = ev.event_recall(d_te.anomaly_id.to_numpy(), rule_pred)
    except NotImplementedError:
        ev_recall = ev_recall_rule = None

    return {
        "seed": seed,
        "sizes": (len(X_tr), len(X_va), len(X_te)),
        "prevalence": {
            k: float(d.is_anomaly.mean())
            for k, d in (("train", d_tr), ("val", d_va), ("test", d_te))
        },
        "test_events": d_te[d_te.is_anomaly == 1].groupby("anomaly_type").anomaly_id.nunique(),
        "threshold": thr,
        "iforest": ev.point_metrics(y_te, pred) | {"pr_auc": ev.pr_auc(y_te, s_te)},
        "rule": ev.point_metrics(y_te, rule_pred),
        "sklearn_predict": ev.point_metrics(y_te, sk_pred),
        "always_normal": ev.point_metrics(y_te, np.zeros_like(y_te)),
        "by_type": ev.recall_by_type(d_te.anomaly_type.to_numpy(), pred),
        "by_type_rule": ev.recall_by_type(d_te.anomaly_type.to_numpy(), rule_pred),
        "event_recall": ev_recall,
        "event_recall_rule": ev_recall_rule,
        "sweep": ev.threshold_sweep(y_te, s_te),
        "forest": forest,
    }


def _table(headers: list[str], rows: list[list]) -> str:
    def fmt(v):
        if v is None:
            return "n/a"
        return f"{v:.3f}" if isinstance(v, float) else str(v)

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in rows]
    return "\n".join(lines)


def _row(name: str, m: dict, pr_auc=None) -> list:
    return [name, m["precision"], m["recall"], m["f1"], pr_auc, m["accuracy"], m["flagged_rate"]]


def write_report(r: dict, seeds: list[dict]) -> str:
    n_tr, n_va, n_te = r["sizes"]
    prev = r["prevalence"]
    ev_line = (
        f"IForest **{r['event_recall']:.3f}** vs z-rule {r['event_recall_rule']:.3f}"
        if r["event_recall"] is not None
        else "TODO: implement `irc.ml.evaluate.event_recall` (Phase 1 exercise)"
    )
    types = sorted(r["by_type"])
    seed_rows = [
        [
            s["seed"],
            s["iforest"]["precision"],
            s["iforest"]["recall"],
            s["iforest"]["f1"],
            s["iforest"]["pr_auc"],
            s["rule"]["f1"],
        ]
        for s in seeds
    ]
    f1s = np.array([s["iforest"]["f1"] for s in seeds])
    aucs = np.array([s["iforest"]["pr_auc"] for s in seeds])
    rule_f1s = np.array([s["rule"]["f1"] for s in seeds])

    md = f"""# Anomaly detection report (Phase 1)

_Generated {
        datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `eval/eval_anomaly.py`. Reproduce: `make eval`._

## Setup
- Data: {DAYS} days x 1-min synthetic metrics ({", ".join(METRICS)}), seed {r["seed"]}.
  Injected labeled anomalies: spike, drift (memory leak), flatline (frozen metric).
- Features: {
        len(FEATURE_COLUMNS)
    } causal window features (value, z60, log_std10, season_diff per metric).
- Split by time: train {n_tr:,} / val {n_va:,} / test {n_te:,} rows.
  Anomaly prevalence: train {prev["train"]:.1%}, val {prev["val"]:.1%}, test {prev["test"]:.1%}.
- Test set events: {", ".join(f"{k} {v}" for k, v in r["test_events"].items())}.
- Model: IsolationForest(200 trees), trained on train features only (no labels).
  Threshold chosen on **val** (best F1) = {r["threshold"]:.4f}, then frozen for test.

## Test results (point level)
{
        _table(
            ["model", "precision", "recall", "F1", "PR-AUC", "accuracy", "flagged"],
            [
                _row("Isolation Forest (val threshold)", r["iforest"], r["iforest"]["pr_auc"]),
                _row(f"Baseline: any abs(z60) > {Z_RULE}", r["rule"]),
                _row('IForest .predict(), contamination="auto"', r["sklearn_predict"]),
                _row("Always 'normal'", r["always_normal"]),
            ],
        )
    }

PR-AUC of a random scorer = prevalence = {prev["test"]:.3f}. PR-AUC is n/a for rows that only
output hard 0/1 labels (no score to rank by).

- "Always normal": accuracy {r["always_normal"]["accuracy"]:.3f} with recall 0. That's why
  accuracy is not a headline metric on imbalanced data.
- `.predict()` with contamination="auto": same scores, different cut-off. sklearn's default
  offset flags only {r["sklearn_predict"]["flagged_rate"]:.1%} of rows, so precision is high
  but recall is {r["sklearn_predict"]["recall"]:.3f}. Contamination moves the threshold,
  not the ranking; choosing the threshold on validation data matters more.

## Recall by anomaly type (test, point level)
{
        _table(
            ["type", "Isolation Forest", f"abs(z60) > {Z_RULE}"],
            [[t, r["by_type"][t], r["by_type_rule"][t]] for t in types],
        )
    }

## Event-level recall (test): incidents with >= 1 flagged minute
{ev_line}

## Threshold sweep (test, for insight only; the threshold used above was picked on val)
{
        _table(
            ["flag top", "threshold", "precision", "recall", "F1"],
            [
                [
                    f"{row['flag_rate_target']:.1%}",
                    row["threshold"],
                    row["precision"],
                    row["recall"],
                    row["f1"],
                ]
                for row in r["sweep"]
            ],
        )
    }

## Robustness across seeds (same protocol, different synthetic data)
{_table(["seed", "precision", "recall", "F1", "PR-AUC", "z-rule F1"], seed_rows)}

Mean +/- std over {len(seeds)} seeds: IForest F1 **{f1s.mean():.3f} +/- {f1s.std():.3f}**,
PR-AUC **{aucs.mean():.3f} +/- {aucs.std():.3f}**; z-rule F1 {rule_f1s.mean():.3f} +/- {
        rule_f1s.std():.3f}.

## Iteration history
- v1 used raw `std10`. Test F1 0.491, flatline recall 0.007: Isolation Forest picks split
  values uniformly in [min, max], and spikes stretch std10 to ~40, so the thin gap between
  "frozen" (std ~0) and "normal noise" (std ~1-3) was almost never split.
- v2 uses `log(std10 + 1e-6)`. Change was validated on the **val** split across 5 seeds
  before looking at test again (val F1 improved on every seed; val flatline recall
  0.00-0.36 -> 0.42-0.84). Drift recall dropped slightly: the best-F1 threshold trades
  some drift minutes for flatline ones.

## Caveats
- Synthetic data: the anomalies are cleaner than real incidents. Numbers show the method
  works and the pipeline is leak-free; they are not a claim about production performance.
- Point-level labels cover the whole drift window, including its first minutes where the leak
  is still inside normal noise. No detector can see those, so drift point recall is capped.
"""
    REPORT.write_text(md, encoding="utf-8")
    return md


def main() -> int:
    main_run = run(MAIN_SEED)
    seeds = [main_run] + [run(s) for s in EXTRA_SEEDS]
    AnomalyModel(main_run["forest"], main_run["threshold"], FEATURE_COLUMNS).save(MODEL_PATH)
    write_report(main_run, seeds)

    m = main_run["iforest"]
    print(
        f"seed {MAIN_SEED} test: precision {m['precision']:.3f}  recall {m['recall']:.3f}  "
        f"F1 {m['f1']:.3f}  PR-AUC {m['pr_auc']:.3f}  (prevalence "
        f"{main_run['prevalence']['test']:.3f})"
    )
    print(
        f"baseline z-rule F1 {main_run['rule']['f1']:.3f}; always-normal accuracy "
        f"{main_run['always_normal']['accuracy']:.3f}"
    )
    print("recall by type:", {k: round(v, 3) for k, v in main_run["by_type"].items()})
    er = main_run["event_recall"]
    print("event recall:", "TODO (your exercise)" if er is None else f"{er:.3f}")
    f1s = [s["iforest"]["f1"] for s in seeds]
    print(f"F1 over seeds {[s['seed'] for s in seeds]}: {np.mean(f1s):.3f} +/- {np.std(f1s):.3f}")
    print(f"wrote {REPORT.relative_to(ROOT)} and {MODEL_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
