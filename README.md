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

## MCP servers (Phase 3)

Built on the official `mcp` Python SDK 2.x (`MCPServer`), stdio transport.

| Server | Tools | Notes |
|---|---|---|
| `metrics-mcp` | `get_metrics(minutes, end)`, `score_anomaly(minutes, end)` | Isolation Forest from Phase 1; labels never exposed |
| `runbooks-mcp` | `search_runbooks(query, k, mode)`, `get_runbook(runbook_id)` + resource `runbook://{id}` | hybrid RAG from Phase 2; ids allow-listed |

```bash
make ingest && make eval  # once: index runbooks, train + save the anomaly model
make mcp-smoke            # spawn both servers over stdio, call every tool
make inspect-metrics      # MCP Inspector UI (needs Node; docs list 22.23+/24.22+/26.12+)
```

Use from Claude Desktop / any MCP client: command `uv`, args
`["--directory", "<repo>", "run", "python", "-m", "irc.mcp_servers.metrics"]`.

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
