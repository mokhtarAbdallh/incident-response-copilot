# High CPU utilization

Runbook ID: high-cpu | Area: compute | Default severity: SEV3 (SEV2 if latency SLO is burning)

## Symptoms
- Container or node CPU above 85% for more than 10 minutes.
- Alert: `CPUThrottlingHigh` or `HighCPUUsage` from Prometheus.
- Requests slow down at the same time; p95 latency rises with CPU.
- `kubectl top pods` shows one deployment using far more CPU than usual.

## Likely causes
- Traffic surge (marketing campaign, retry storm from a client, bot traffic).
- A hot code path after a deploy: an O(n^2) loop, regex backtracking, missing cache.
- CPU limits set too low, so the container is throttled by the CFS quota.
- A runaway background job or cron competing with request handling.

## Diagnosis
1. Check request rate: did RPS go up, or did CPU per request go up?
2. `kubectl top pods -n <ns> --sort-by=cpu` to find the hot pods.
3. Compare with the last deploy time (`kubectl rollout history deploy/<name>`).
4. Look at `container_cpu_cfs_throttled_seconds_total`; throttling means the limit is the bottleneck.
5. If one pod only: take a profile (py-spy, pprof, async-profiler) from that pod.

## Mitigation
- Scale out: `kubectl scale deploy/<name> --replicas=<n+2>` or raise HPA max replicas.
- If a recent deploy caused it, roll back (see runbook bad-deploy-rollback).
- If a single abusive client: rate-limit it at the ingress.

## Remediation proposal
- Action: scale deployment from N to N+2 replicas.
- Risk: low. Costs more compute; does not fix a code regression.
- Rollback: scale back to N once CPU is below 60% for 30 minutes.

## Escalation
Page the owning service team if CPU stays above 90% after scaling, or if latency SLO burn rate > 10x.
