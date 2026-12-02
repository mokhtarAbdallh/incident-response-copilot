# Incident Response Copilot

Multi-agent DevOps incident-response copilot: agents talk over **A2A**, use tools over **MCP**, with an
Isolation Forest anomaly detector, hybrid-search RAG over runbooks, and human-approved remediation.

> Work in progress. See `docs/PLAN.md` for phases. Metrics table arrives in Phase 6.

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/), Docker, GNU make.

```bash
cp .env.example .env      # then fill in keys if needed
make install              # uv sync (downloads Python 3.12 if missing)
make up                   # Postgres + pgvector, waits until healthy
make db-check             # prints pgvector version
make test
make eval
```

## Layout

| Path | What |
|---|---|
| `src/irc/agents/{triage,anomaly,runbook,remediation}` | A2A agents (triage = client/orchestrator) |
| `src/irc/mcp_servers/{metrics,runbooks}` | MCP tool servers |
| `src/irc/ml` | synthetic data, features, Isolation Forest |
| `src/irc/common` | shared models + settings |
| `data/runbooks` | markdown runbooks |
| `eval/` | eval scripts + generated reports |
| `tests/` | pytest |
| `docs/` | plan + learning log |

## Windows note
The Makefile keeps uv's managed Python in `.uv-python/` (gitignored). This avoids an AppData
virtualization issue when running inside sandboxed apps.
