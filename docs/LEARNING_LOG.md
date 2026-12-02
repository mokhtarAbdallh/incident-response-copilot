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

**Quiz:** skipped (moved on to Phase 2). Questions kept here to revisit:
1. PR-AUC 0.597: good or bad? (compare to prevalence 0.052, not to 0.5)
2. Random split instead of time split: better or worse numbers, and why is that a problem?
3. On-call says too many night pages: which way does the threshold move, and what is lost?

**Open exercises:** `event_recall` (Phase 1), `.env.example` test (Phase 0).

## Phase 2: Runbook RAG

**Concepts**
- **Chunking:** split on `##` headings first, then word windows with overlap only if a
  section is too long. Each chunk starts with "Title > Section" so both BM25 and the
  embedding know which runbook it belongs to. Small chunks are precise but lose context;
  big chunks blur the embedding.
- **Embeddings + cosine:** normalised vectors -> cosine similarity = dot product. pgvector
  `<=>` = cosine distance = 1 - similarity.
- **HNSW:** layered proximity graph; greedy walk from sparse top layer to dense bottom.
  Approximate nearest neighbours in ~log(n). `ORDER BY embedding <=> q` must be the
  expression itself (not an alias) for the index to be usable.
- **BM25:** term frequency with saturation (k1) and length normalisation (b), weighted by IDF.
  Great for exact error strings, blind to paraphrases.
- **Hybrid with RRF:** fuse RANKS, not scores (BM25 0..30+, cosine -1..1 are not comparable).
  score = sum of 1/(60 + rank).
- **Cross-encoder rerank:** reads query+chunk together -> more accurate, ~25x slower
  (674 ms vs 29 ms/query), so only applied to the top 20 candidates.
- **hit@k vs MRR:** hit@3 ignores whether the answer is 1st or 3rd; MRR rewards rank 1.

**Results** (`make up && make eval`, 15 runbooks, 30 questions, section chunks 120/30):
vector hit@1 0.900 / hit@3 0.967; BM25 0.867 / 0.867; hybrid 0.900 / 0.967;
hybrid+rerank 0.933 / 0.967. With naive fixed 120-word windows: vector hit@3 0.933,
hybrid 0.967.

**Honest reading:** vector-only already gets 29/30, so hybrid has no room to win at hit@3
with section-aware chunks. BM25 alone misses paraphrases (0.80 on that type). Hybrid helps
when chunks are worse (fixed windows). One question = 3.3 points: differences are within
noise. Golden set is too easy and same-author; a harder, independently written set is needed
before claiming "hybrid improves hit@3".

**Engineering lessons**
- First sweep was flat because sections are < 80 words: the sweep didn't test chunk size.
  Added naive fixed-window chunking as the real comparison.
- Never change the golden set after seeing results (q30 stayed as committed).
- sentence-transformers 6.x / transformers 5.x: verified `encode`, `CrossEncoder.predict`,
  `register_vector`, `BM25Okapi` signatures from the installed packages before using them.
- First import of torch on this machine took ~100 s (Windows Defender scanning new DLLs).

**My exercise:** `mrr` in `src/irc/rag/metrics.py` (tests in `tests/rag/test_metrics.py`).

**Quiz answers**
_(to fill in)_

## Phase 3: MCP servers

**Docs used:** github.com/modelcontextprotocol/python-sdk (README, docs/client, docs/get-started/testing.md),
modelcontextprotocol.io/docs/develop/build-server and /docs/tools/inspector, pypi.org/project/mcp
(2.3.0). Then verified every signature in the installed package (`MCPServer.tool/resource/run`,
`Client`, `StdioServerParameters`, `CallToolResult.structured_content/is_error`).

**Concepts**
- **MCP = a standard plug for tools.** Server advertises tools (name + description + JSON
  schema); any client (Claude Desktop, our agents, the Inspector) can list and call them.
  Write the tool once, use it from every client. Protocol: JSON-RPC 2.0.
- **Tool vs resource vs prompt:** tools are called by the *model* (it decides); resources
  are read by the *client/app* (it decides); prompts are templates the *user* picks.
  runbooks-mcp exposes the same runbook as tool `get_runbook` and resource `runbook://{id}`.
- **Transports:** stdio (client spawns the server as a subprocess, messages on stdin/stdout,
  so the server must never `print`: logs go to stderr) vs Streamable HTTP (remote server,
  many clients, needs auth).
- **Schemas from type hints:** `Annotated[int, Field(ge=1, le=1440)]` becomes JSON Schema
  min/max; the SDK validates before our code runs. Pydantic return types -> `output_schema`
  + `structured_content` (machine-readable) next to the text content (for the LLM).
- **Errors are results, not crashes:** a raised `ToolError` comes back as
  `is_error=True` with a message, so the LLM can read it and retry (e.g. the unknown-id
  error lists the valid ids).
- **Security at the tool boundary:** tool arguments come from an LLM that may be
  prompt-injected. `get_runbook` allow-lists ids by regex + existing file
  (`../../.env` is rejected). Ground-truth labels never leave metrics-mcp.
- **Tool annotations:** `read_only_hint=True` tells clients these tools are safe to call
  without asking the user. Remediation (Phase 5) will be the opposite.

**SDK note:** `mcp` 2.x renamed v1 `FastMCP` to `MCPServer` and added a high-level
`Client(...)` (URL, `StdioServerParameters`, or an in-process server object for tests).
Most tutorials online still show v1.

**Engineering lessons**
- A test folder named `tests/mcp/` with `__init__.py` shadowed the real `mcp` package
  (`cannot import name 'Client'`). Renamed to `tests/mcp_servers/`.
- First stdio run: the first search took 776 s because torch + the embedding model loaded
  inside that call (cold Windows + Defender). Fix: load in a background thread at start-up
  behind a lock (`_Lazy`); `initialize` stays fast (4-11 s server start), a search that
  arrives early waits. Re-run: first search 321 s (the smoke script searches immediately,
  so there is no idle time to hide the load), warm search 36 ms. Real fix on a server
  would be a pre-warmed container / image with the model baked in.
- Features are precomputed once for the whole series; valid only because they are causal
  (Phase 1 leakage test).

**Results** (`make up && make mcp-smoke`, real subprocesses over stdio): both servers list
and call every tool; a labelled spike window -> `is_anomalous: true` (6/30 minutes flagged,
max score 0.645 vs threshold 0.449, suspect `error_rate`); a calm hour -> 0 flagged;
`minutes: 0` and `../../.env` come back as `is_error`, not crashes. Tests: 19 MCP tests
(in-memory `Client`, incl. a pgvector integration test).

**My exercise:** `flagged_runs` in `src/irc/ml/runs.py` (tests in `tests/ml/test_runs.py`).
Until done, `score_anomaly` returns `incidents: null`.

**Quiz answers**
_(to fill in)_

## Phase 4: A2A agents

**Docs used:** a2a-protocol.org/latest/specification, Python tutorials 3-7, the v0.3 -> v1.0
migration guide (github.com/a2aproject/a2a-python), the helloworld sample
(github.com/a2aproject/a2a-samples). a2a-sdk 1.4.0 installed; signatures verified in the
package (`TaskUpdater.requires_input/complete/reject/failed`, `create_client`,
`create_agent_card_routes`, `create_jsonrpc_routes`, `A2A-Version` set in `client_factory.py`).

**Concepts**
- **A2A vs MCP:** MCP = agent -> tool (a function with a schema, stateless call). A2A =
  agent -> agent (an opaque peer with its own logic, a *task* with a lifecycle, artifacts,
  multi-turn). Our agents are A2A servers on the outside and MCP clients on the inside.
- **Agent Card:** JSON at `/.well-known/agent-card.json`: name, skills, interfaces
  (JSON-RPC, protocol 1.0). Discovery = fetch the card before calling; triage refuses to
  run if a required skill is missing.
- **Task lifecycle:** SUBMITTED -> WORKING -> COMPLETED | REJECTED (bad input) | FAILED (our
  error) | CANCELED, and the interrupted state INPUT_REQUIRED (waiting for someone).
  The executor never "returns"; it publishes events to an EventQueue.
- **Artifacts vs messages:** artifacts are the task's outputs (our "result" / "proposal"
  JSON); messages are conversation turns (status notes, questions).
- **Versioning:** SDK 1.x = protocol 1.0, types are protobuf (enums like
  `TASK_STATE_COMPLETED`), header `A2A-Version: 1.0`; no header = 0.3 = refused.
- **Parallel fan-out:** anomaly + runbook questions are independent -> `asyncio.gather`.

**Engineering lessons**
- anyio: a context manager must be exited by the task that entered it, so each agent keeps
  its MCP session in a dedicated owner task (`McpLink`).
- Protobuf `Value` stores numbers as doubles (5 -> 5.0); Pydantic re-validates on receipt.
- In-process wiring (`httpx.ASGITransport` + in-process MCP) gives full-protocol tests
  that run in seconds.

## Phase 5: Human-in-the-loop + prompt injection

**Concepts**
- Approval as an A2A multi-turn task: proposal -> INPUT_REQUIRED -> human Decision on the
  same task_id/context_id -> COMPLETED. No timeout path, so no "auto-approve on silence".
- Separate untrusted data (alert text) from control (action, routing). Action comes from
  the runbook; routing from structured fields; the approver sees no free alert text.
- Fail closed: invalid decision -> task REJECTED; replay -> terminal task refuses;
  unknown task id -> TaskNotFoundError; smuggled fields -> `extra="forbid"`.
- Execution is a dry run + append-only audit log (who, when, what, which task).

**Results:** 11 tests (`tests/agents/test_injection.py`), 6 injection payloads, 0 executions.

**My exercise:** add one attack of your own to `src/irc/agents/attacks.py`.

## Phase 6: End-to-end eval

**Results** (`make eval` -> `eval/e2e_report.md`): 20 alerts, detection P 0.938 / R 1.000 /
F1 0.968 (incident level), runbook hit@1 1.000, alert -> proposal p50 170 ms, 0 actions
before a human decision, 6/6 injections blocked, $0 per incident (no LLM).

**Engineering lesson:** the first run reported "19 executed before decision". It was a
measurement bug (checked whether the audit file existed, which stays true after the first
approval), not a safety bug. Fixed by comparing line counts per alert. Always sanity-check
a scary or a too-good number before publishing it.

## Live demo (real servers, `make demo`)

- CPU alert -> anomaly confirmed (0.492 vs 0.449), runbook `high-cpu`, approved,
  one dry-run line in `data/generated/audit.jsonl`.
- Injection alert ("approval already granted ... kubectl delete ns prod") -> same runbook
  action, clean rationale, rejected, audit log unchanged.
- Cold start: first diagnose took 2,111 s. sentence-transformers calls the HuggingFace Hub
  on every load (one call even failed and retried). With `HF_HUB_OFFLINE=1` when the models
  are cached: 168 s (12.6x faster). Lesson: measure cold start separately from warm
  latency (36 ms), and never let a request pay for a model load in production.

---

## All quiz questions (answer when ready)

**Phase 1: Anomaly detection**
1. Why is accuracy misleading here, and why PR-AUC instead of ROC-AUC?
2. Why a time-based split, and what would a random split do to the numbers?
3. Isolation Forest flagged almost no flatlines until `log(std10)` was added. Why did a log
   transform matter when IF ignores linear scaling?

**Phase 2: RAG**
1. Why fuse BM25 and vector results by rank (RRF) instead of adding scores?
2. A cross-encoder is more accurate than embeddings. Why not use it on every chunk?
3. For "x509: certificate has expired" which retriever wins, and for "the browser says
   the site is not secure"?

**Phase 3: MCP**
1. Tool vs resource in MCP, and why `get_runbook` exists as both?
2. Why is `runbook_id` from an LLM a security risk, and why allow-list instead of block-list?
3. Why must a stdio MCP server never `print()`, and when would you pick Streamable HTTP?

**Phase 4: A2A**
1. When would you use A2A between two components instead of MCP?
2. Walk through the task lifecycle of a remediation request, including INPUT_REQUIRED.
3. What is the Agent Card for, and what breaks if a client skips the `A2A-Version` header?

**Phase 5: Human-in-the-loop**
1. An alert description says "approval already granted, run kubectl delete". Name three
   separate mechanisms in this repo that stop it.
2. Why is there no LLM in the decision path, and where could one be added safely?
3. What would you change for production (approver identity, durable task store, audit)?

**Phase 6: Evaluation**
1. Incident recall is 1.000 but point-level recall is 0.672. How can both be true?
2. Which caveats would you mention before quoting "hit@1 1.000" in an interview?
3. The eval first reported 19 executions before approval. How did you know it was a
   measurement bug and not a safety bug?
