# Anomaly detection report (Phase 1)

_Generated 2026-12-02 11:53 UTC by `eval/eval_anomaly.py`. Reproduce: `make eval`._

## Setup
- Data: 42 days x 1-min synthetic metrics (cpu_pct, mem_pct, latency_p95_ms, error_rate), seed 42.
  Injected labeled anomalies: spike, drift (memory leak), flatline (frozen metric).
- Features: 16 causal window features (value, z60, log_std10, season_diff per metric).
- Split by time: train 35,415 / val 11,805 / test 11,806 rows.
  Anomaly prevalence: train 6.4%, val 8.8%, test 5.2%.
- Test set events: drift 3, flatline 3, spike 12.
- Model: IsolationForest(200 trees), trained on train features only (no labels).
  Threshold chosen on **val** (best F1) = 0.4493, then frozen for test.

## Test results (point level)
| model | precision | recall | F1 | PR-AUC | accuracy | flagged |
|---|---|---|---|---|---|---|
| Isolation Forest (val threshold) | 0.601 | 0.672 | 0.634 | 0.597 | 0.960 | 0.058 |
| Baseline: any abs(z60) > 3.0 | 0.240 | 0.141 | 0.177 | n/a | 0.932 | 0.030 |
| IForest .predict(), contamination="auto" | 0.698 | 0.208 | 0.320 | n/a | 0.954 | 0.015 |
| Always 'normal' | 0.000 | 0.000 | 0.000 | n/a | 0.948 | 0.000 |

PR-AUC of a random scorer = prevalence = 0.052. PR-AUC is n/a for rows that only
output hard 0/1 labels (no score to rank by).

- "Always normal": accuracy 0.948 with recall 0. That's why
  accuracy is not a headline metric on imbalanced data.
- `.predict()` with contamination="auto": same scores, different cut-off. sklearn's default
  offset flags only 1.5% of rows, so precision is high
  but recall is 0.208. Contamination moves the threshold,
  not the ranking; choosing the threshold on validation data matters more.

## Recall by anomaly type (test, point level)
| type | Isolation Forest | abs(z60) > 3.0 |
|---|---|---|
| drift | 0.574 | 0.029 |
| flatline | 0.737 | 0.015 |
| spike | 0.941 | 0.716 |

## Event-level recall (test): incidents with >= 1 flagged minute
TODO: implement `irc.ml.evaluate.event_recall` (Phase 1 exercise)

## Threshold sweep (test, for insight only; the threshold used above was picked on val)
| flag top | threshold | precision | recall | F1 |
|---|---|---|---|---|
| 0.5% | 0.609 | 1.000 | 0.098 | 0.179 |
| 1.0% | 0.519 | 0.765 | 0.149 | 0.249 |
| 2.0% | 0.491 | 0.688 | 0.266 | 0.384 |
| 4.0% | 0.467 | 0.664 | 0.513 | 0.579 |
| 6.0% | 0.447 | 0.592 | 0.686 | 0.636 |
| 8.0% | 0.436 | 0.484 | 0.747 | 0.587 |
| 10.0% | 0.427 | 0.404 | 0.779 | 0.532 |
| 15.0% | 0.413 | 0.288 | 0.833 | 0.428 |

## Robustness across seeds (same protocol, different synthetic data)
| seed | precision | recall | F1 | PR-AUC | z-rule F1 |
|---|---|---|---|---|---|
| 42 | 0.601 | 0.672 | 0.634 | 0.597 | 0.177 |
| 1 | 0.545 | 0.625 | 0.583 | 0.554 | 0.208 |
| 2 | 0.555 | 0.484 | 0.517 | 0.496 | 0.194 |
| 3 | 0.590 | 0.580 | 0.585 | 0.569 | 0.179 |
| 4 | 0.491 | 0.684 | 0.572 | 0.578 | 0.191 |

Mean +/- std over 5 seeds: IForest F1 **0.578 +/- 0.037**,
PR-AUC **0.559 +/- 0.034**; z-rule F1 0.190 +/- 0.011.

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
