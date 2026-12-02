# Learning log

## Phase 0: Scaffold

**Concepts**
- **uv + lockfile:** `pyproject.toml` declares ranges; `uv.lock` pins exact versions, so every machine (and CI) gets the same environment. `uv run` executes inside `.venv` without activating it.
- **`src/` layout:** tests import the *installed* package, not files that happen to sit in the cwd, so packaging mistakes show up early.
- **12-factor config:** settings come from env vars (`.env` locally); `.env.example` documents them; secrets never go into git. `SecretStr` hides values in logs/reprs.
- **docker-compose + init scripts:** `/docker-entrypoint-initdb.d` runs only on first init of an empty volume, which is why `CREATE EXTENSION vector` lives there.
- **tests vs evals:** tests are pass/fail correctness; evals produce numbers.

**My exercise:** `test_env_example_covers_every_setting` in `tests/test_scaffold.py`.

**Quiz answers**
_(to fill in)_

**What I got wrong**
_(to fill in)_
