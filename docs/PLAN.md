# Phase plan (~8-9 hours)

- **Phase 0: Scaffold (30 min).** Repo, tooling, docker-compose, CLAUDE.md in place.
- **Phase 1: Data + ML anomaly model (1.5 h).** Synthetic metrics (CPU, memory, latency, error rate) with seasonality, noise, injected labeled anomalies (spike, drift, flatline). Isolation Forest with time-window features. Time-based split; precision, recall, F1, PR-AUC, threshold sweep. Learn: contamination, why accuracy lies on imbalanced data, time-series leakage. Output: `eval/anomaly_report.md`.
- **Phase 2: Runbook RAG (1.5 h).** ~15 runbooks; chunk, embed, pgvector; hybrid search (BM25 + vector), optional rerank. Golden set ~25 question→runbook pairs; hit@k and MRR; vector-only vs hybrid. Learn: chunk size/overlap, HNSW, cosine, hybrid search. Output: `eval/rag_report.md`.
- **Phase 3: Two MCP servers (1 h).** `metrics-mcp` (get_metrics, score_anomaly), `runbooks-mcp` (search_runbooks). Test with MCP inspector. Learn: tools vs resources, JSON schemas for tools.
- **Phase 4: A2A agents (2 h).** Anomaly, Runbook, Remediation as A2A servers with agent cards + skills; Triage as A2A client that delegates and merges. Tasks/artifacts, long-running task + status updates. Learn: agent card, task lifecycle, A2A vs MCP, discovery.
- **Phase 5: Human-in-the-loop remediation (45 min).** Proposal (action, risk, rollback); CLI/FastAPI approve/reject; nothing executes without approval. Prompt-injection test.
- **Phase 6: End-to-end eval + demo (1 h).** Replay 20 synthetic incidents. Detection P/R, retrieval hit@k, alert→proposal latency, cost per incident. Mermaid diagram, README with 2-minute demo script, recorded demo.
- **Stretch:** Terraform + ECS Fargate, GitHub Actions (tests + eval on push), Langfuse tracing, model drift check.

## Definition of done
- `make up && make demo` runs the full flow locally.
- `make test` and `make eval` pass and print real numbers.
- README has architecture diagram, how to run, and the final metrics table.
- `docs/LEARNING_LOG.md` has quiz answers per phase.

## CV bullets (fill only with real measured numbers)
- Built a multi-agent incident-response system using A2A and MCP with N agents ...
- Trained an Isolation Forest anomaly detector reaching X precision / Y recall ...
- Built hybrid-search RAG over N runbooks, improving hit@3 from X% to Y% vs vector-only ...
- Enforced human-in-the-loop approval and tested against prompt-injection attempts ...
