# Incident Response Copilot

## Project
A multi-agent DevOps incident-response copilot. Four agents talk to each other over the A2A (Agent2Agent) protocol and use their tools through MCP. One agent is a real ML model (anomaly detection) that I train and evaluate myself. One agent is a RAG system over runbooks. Remediation always requires human approval.

Goal: a working, demo-able MVP in one day, with real evaluation numbers I can put on my CV, and with me understanding every part well enough to explain it in an interview.

## Architecture

```
Alert (JSON) ──> Triage Agent (A2A client / orchestrator)
                    ├─A2A─> Anomaly Agent    (MCP: metrics server; sklearn Isolation Forest)
                    ├─A2A─> Runbook Agent    (MCP: runbook search server; RAG on pgvector)
                    └─A2A─> Remediation Agent(proposes action, waits for human approval)
```

## Stack (change only if I agree)
- Python 3.12, `uv` for deps, FastAPI, Pydantic v2, pytest, ruff
- `a2a-sdk` (official A2A Python SDK) and the official `mcp` Python SDK
- scikit-learn (Isolation Forest), pandas, numpy
- Postgres + pgvector via docker-compose
- Embeddings: local `sentence-transformers` for dev (no cost); LLM provider configurable by env var (Anthropic API or Amazon Bedrock)
- Metrics: a synthetic time-series generator with injected, labeled anomalies (so I can compute precision/recall). Prometheus/Grafana only as a stretch goal.

## Rules for how you work with me (IMPORTANT — I am here to learn)
1. One phase at a time. Never start the next phase until I say "next".
2. Explain before you code. Before each phase, explain in plain words: what we build, why this design, and the 2-3 concepts involved. Keep it short.
3. Small steps. Prefer many small commits over one big dump. Commit after each working step.
4. I write some code myself. In each phase, pick one small, meaningful piece (e.g. the evaluation function, the chunker) and leave it as a TODO for me. Review it when I'm done.
5. After each phase, quiz me with 3 interview-style questions about what we just built, and wait for my answers before giving yours.
6. Never invent library APIs. For `a2a-sdk` and `mcp`, first read the official docs and official samples (a2a-protocol.org, github.com/a2aproject/A2A, modelcontextprotocol.io), then write code against what you actually read. Tell me which docs you used.
7. Tests and numbers. Every phase ends with a passing test or an evaluation script that prints real metrics. No claimed result without a command that reproduces it.
8. Keep secrets out of git (`.env`, `.gitignore`). No hard-coded keys.
9. Keep a running `docs/LEARNING_LOG.md`: per phase, the concepts, my quiz answers, and what I got wrong.

## Known gotchas
- A2A: the agent card is served at `/.well-known/agent-card.json`. Clients must send the `A2A-Version: 1.0` header; a missing header is treated as 0.3. SendMessage is blocking by default. Verify against the current spec before relying on this.
- Windows + Claude desktop app: uv's default Python dir (AppData\Roaming) is virtualized by the app sandbox and breaks uv's junction links. The Makefile sets `UV_PYTHON_INSTALL_DIR=.uv-python` (project-local, gitignored). When running uv directly inside the app, set it first.

## Phase plan
See `docs/PLAN.md`.
