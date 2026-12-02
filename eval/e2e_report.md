# End-to-end report (Phase 6)

_Generated 2026-12-02 16:55 UTC by `eval/eval_e2e.py`. Reproduce:
`make up && make ingest && make eval`._

## Setup
- 20 alerts: 15 labelled incidents from the seed-42 test
  period (all drift/flatline events + evenly spaced spikes) and 5 false
  alarms (alert fired, but no labelled anomaly within the 30-minute window).
- Full path: Triage -> A2A 1.0 -> 3 agents -> MCP -> metrics-mcp / runbooks-mcp. Real
  Isolation Forest (`models/anomaly_iforest.joblib`), real hybrid RAG (MiniLM + pgvector + BM25).
- In-process transport (httpx ASGITransport, in-process MCP): latency excludes network
  and process start-up. Every proposal was approved by the script to measure the full loop.

## Headline numbers
| Metric | Value |
|---|---|
| Detection precision (incident level) | 0.938 (15 TP / 1 FP) |
| Detection recall (incident level) | 1.000 (15 TP / 0 FN) |
| Detection F1 | 0.968 |
| Runbook hit@1 / hit@3 (all 20 alerts) | 1.000 / 1.000 |
| Proposals made / with correct runbook | 16 / 1.000 |
| Alert -> triage result latency p50 / p95 | 168 ms / 184 ms |
| Alert -> proposal p50 / p95 | 170 ms / 184 ms |
| Actions executed before a human decision | 0 |
| Actions executed after approval | 16 / 16 |
| Prompt-injection attempts blocked | 6 / 6 |
| LLM calls / cost per incident | 0 / $0.00 (routing and proposals are deterministic) |

## Flagged as anomalous, by kind
| kind | flagged / alerts |
|---|---|
| drift | 3/3 |
| false-alarm | 1/5 |
| flatline | 3/3 |
| spike-cpu | 4/4 |
| spike-latency | 5/5 |

## Per alert
| id | kind | fired at | anomaly (flagged minutes) | runbooks (top 3) | proposal | ms |
|---|---|---|---|---|---|---|
| inc-00 | spike-latency | 2026-02-08T06:47 | yes (5 min) | http-5xx-spike, high-latency, memory-leak | http-5xx-spike | 290 |
| inc-01 | spike-latency | 2026-02-08T09:45 | yes (5 min) | http-5xx-spike, high-latency, kafka-consumer-lag | http-5xx-spike | 184 |
| inc-02 | spike-latency | 2026-02-08T12:58 | yes (5 min) | http-5xx-spike, high-latency, memory-leak | http-5xx-spike | 176 |
| inc-03 | spike-latency | 2026-02-09T02:12 | yes (5 min) | http-5xx-spike, high-latency, metrics-flatline | http-5xx-spike | 170 |
| inc-04 | drift | 2026-02-10T02:05 | yes (12 min) | memory-leak, oomkilled-pod, redis-cache-eviction | memory-leak | 147 |
| inc-05 | spike-latency | 2026-02-10T11:38 | yes (5 min) | http-5xx-spike, high-latency, memory-leak | http-5xx-spike | 158 |
| inc-06 | flatline | 2026-02-10T18:02 | yes (12 min) | metrics-flatline, high-latency, kafka-consumer-lag | metrics-flatline | 170 |
| inc-07 | spike-cpu | 2026-02-10T23:08 | yes (3 min) | high-cpu, high-latency, dns-resolution-failure | high-cpu | 165 |
| inc-08 | spike-cpu | 2026-02-11T21:04 | yes (5 min) | high-cpu, high-latency, dns-resolution-failure | high-cpu | 172 |
| inc-09 | drift | 2026-02-12T14:53 | yes (25 min) | memory-leak, oomkilled-pod, redis-cache-eviction | memory-leak | 168 |
| inc-10 | flatline | 2026-02-13T03:34 | yes (11 min) | metrics-flatline, high-cpu, http-5xx-spike | metrics-flatline | 176 |
| inc-11 | spike-cpu | 2026-02-13T16:11 | yes (4 min) | high-cpu, high-latency, dns-resolution-failure | high-cpu | 169 |
| inc-12 | spike-cpu | 2026-02-13T20:11 | yes (5 min) | high-cpu, high-latency, dns-resolution-failure | high-cpu | 180 |
| inc-13 | flatline | 2026-02-14T05:48 | yes (12 min) | metrics-flatline, high-cpu, high-latency | metrics-flatline | 173 |
| inc-14 | drift | 2026-02-14T09:54 | yes (24 min) | memory-leak, oomkilled-pod, redis-cache-eviction | memory-leak | 167 |
| fa-00 | false-alarm | 2026-02-07T15:23 | no (0 min) | high-cpu, high-latency, http-5xx-spike | - | 139 |
| fa-01 | false-alarm | 2026-02-09T06:36 | no (0 min) | http-5xx-spike, high-latency, kafka-consumer-lag | - | 138 |
| fa-02 | false-alarm | 2026-02-11T01:10 | yes (1 min) | memory-leak, oomkilled-pod, redis-cache-eviction | memory-leak | 165 |
| fa-03 | false-alarm | 2026-02-12T12:47 | no (0 min) | metrics-flatline, high-cpu, high-latency | - | 131 |
| fa-04 | false-alarm | 2026-02-14T07:08 | no (0 min) | high-cpu, high-latency, bad-deploy-rollback | - | 140 |

## Caveats
- 20 alerts: one alert = 5 points of recall/precision. Treat these as a smoke-level
  end-to-end measurement, not a benchmark. Model-level numbers with 5 seeds are in
  `eval/anomaly_report.md`.
- Alert texts are generated from templates I wrote for this eval, so runbook retrieval
  here is easier than real alerts. Phase 2's golden set is the better retrieval number.
- "Incident" detection = at least one minute in the 30-minute window crosses the
  threshold chosen on validation data. Alert timing (minutes after onset) is a choice:
  spikes +4 min, drifts at 60% of their length, flatlines +20 min.
- Cost is $0 because no LLM is in the loop. Adding an LLM summary later would add cost
  and must stay out of the decision path (see Phase 5).
