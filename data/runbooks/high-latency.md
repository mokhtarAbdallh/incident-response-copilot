# High request latency (p95 / p99)

Runbook ID: high-latency | Area: application | Default severity: SEV3 (SEV2 if latency SLO burn rate is high)

## Symptoms
- p95 or p99 latency above the SLO (for example p95 > 500 ms) for more than 10 minutes.
- Error rate is mostly normal, but requests are slow; some clients time out.
- Alert: `LatencySLOBurnRate` or `HighP99Latency`.

## Likely causes
- A slow dependency: database query, cache misses, external API.
- Saturation: CPU throttling, thread/worker pool full, connection pool waits.
- Garbage collection pauses (JVM, Go, Node) under memory pressure.
- Noisy neighbour on the node or network congestion between zones.
- A new slow query after a deploy (missing index, N+1 queries).

## Diagnosis
1. Is it all endpoints or one? One endpoint -> code or query; all -> saturation or infra.
2. Use tracing to find the slow span (DB, cache, HTTP client).
3. Check `pg_stat_statements` for queries whose mean time went up.
4. Check CPU throttling and GC pause metrics on the pods.
5. Check cache hit rate (see runbook redis-cache-eviction).

## Mitigation
- Scale out if saturated (CPU or worker pool).
- Roll back if latency started with a deploy.
- Add the missing index or disable the slow feature with a flag.
- Increase client timeouts only as a last resort; it hides the problem.

## Remediation proposal
- Action: scale deployment by +2 replicas and open a ticket for the slow query.
- Risk: low. Does not help if the bottleneck is the database.
- Rollback: scale back to the original replica count.

## Escalation
Page the service owner if p99 stays above 2x SLO for 30 minutes.
