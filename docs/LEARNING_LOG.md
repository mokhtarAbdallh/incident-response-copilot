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
