# Learning log

## Phase 0: Scaffold

**Concepts**
- **uv + lockfile:** `pyproject.toml` declares ranges; `uv.lock` pins exact versions, so every machine (and CI) gets the same environment. `uv run` executes inside `.venv` without activating it.
- **`src/` layout:** tests import the *installed* package, not files that happen to sit in the cwd, so packaging mistakes show up early.
- **12-factor config:** settings come from env vars (`.env` locally); `.env.example` documents them; secrets never go into git. `SecretStr` hides values in logs/reprs.
- **docker-compose + init scripts:** `/docker-entrypoint-initdb.d` runs only on first init of an empty volume, which is why `CREATE EXTENSION vector` lives there.
- **tests vs evals:** tests are pass/fail correctness; evals produce numbers.

**My exercise:** `test_env_example_covers_every_setting` in `tests/test_scaffold.py`.

**Quiz (asked for model answers instead of answering first)**
1. *pyproject.toml vs uv.lock?* pyproject declares allowed ranges; uv.lock pins exact versions
   (including transitive deps). Without the lock, CI can resolve newer versions than my laptop
   → "works on my machine".
2. *New SQL file in docker-entrypoint-initdb.d never runs?* Init scripts run only on first
   start with an empty data volume. Dev fix: `docker compose down -v` then `make up`.
   Real systems: migrations (e.g. Alembic), not init scripts.
3. *Why eval/ separate from tests/, and no "F1 > 0.8" test?* Tests = fast, deterministic
   pass/fail on correctness; evals = numbers to track. A hard F1 threshold breaks on data/seed
   changes without any bug, tempts tuning to the test, and is slow. Test model *behaviour*
   instead (e.g. obvious spike scores higher than a normal point; no leakage in the split).

**What I got wrong**
- Did not attempt the quiz myself. Next phase: answer first, then compare.

**Real-world issues hit while scaffolding**
- Healthcheck via Unix socket went green during init (temp server is socket-only) → probe TCP.
- fsync in Docker Desktop/WSL was seconds per file → dev-only `fsync=off`, never in prod.

## Phase 1: Data + ML anomaly model

**Concepts**
- **Isolation Forest:** random trees split on a random feature at a random value between its
  min and max. Anomalies are "few and different", so they get isolated in few splits. Short
  average path = high anomaly score. Unsupervised: labels are only used for evaluation.
- **Contamination:** in sklearn it only sets the `.predict()` cut-off (fraction of *training*
  data flagged). It does not change scores. We pick our own threshold on val instead.
  Measured: `.predict()` with "auto" gave recall 0.208 vs 0.672 with the val threshold.
- **Accuracy lies on imbalanced data:** test prevalence 5.2%, so "always normal" scores
  accuracy 0.948 with recall 0. Use precision / recall / F1 / PR-AUC (random = prevalence).
- **Time-series leakage:** random split (neighbouring minutes in train and test), centered
  windows, or picking the threshold on test all inflate metrics. Guarded by time split
  60/20/20, trailing windows + `shift`, a test that tampers with the future and checks the
  past doesn't move, and threshold selection on val only.
- **Feature transforms matter for IF:** it ignores linear rescaling but not non-linear ones.
  `log(std10)` took flatline recall from 0.007 to 0.737 (validated on val first).
- **Point vs event metrics:** labels cover the whole drift window, so point recall
  under-counts what on-call cares about: "did each incident fire an alert?"

**Results** (`make eval`, seed 42 test): precision 0.601, recall 0.672, F1 0.634,
PR-AUC 0.597 (random 0.052). z-rule baseline F1 0.177. 5 seeds: F1 0.578 +/- 0.037.

**My exercise:** `event_recall` in `src/irc/ml/evaluate.py` (tests in `tests/ml/test_evaluate.py`).

**Quiz answers**
_(to fill in)_

**What I got wrong**
_(to fill in)_
