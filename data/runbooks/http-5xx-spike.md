# HTTP 5xx error rate spike

Runbook ID: http-5xx-spike | Area: application | Default severity: SEV2 (SEV1 if > 20% of requests fail)

## Symptoms
- Error rate (5xx / total requests) jumps above 2%, often together with higher latency.
- Alert: `HighErrorRate` or SLO burn-rate alert on availability.
- Users see "500 Internal Server Error", "502 Bad Gateway" or "503 Service Unavailable".
- Load balancer logs show many upstream errors.

## Likely causes
- A bad deploy (check if the spike starts at the rollout time).
- A dependency is down or slow: database, cache, third-party API.
- Pods restarting (OOMKilled, CrashLoopBackOff), so the load balancer hits dead backends.
- Upstream timeouts: 504 means the gateway gave up waiting.

## Diagnosis
1. Split errors by status code: 500 = app bug, 502/503 = no healthy backend, 504 = timeout.
2. Split by endpoint and by pod: one endpoint -> code path; one pod -> bad instance.
3. Correlate with deploys, config changes, and feature flag changes in the last hour.
4. Check dependency dashboards (DB connections, cache, external APIs).
5. Read the top error messages in the application logs for the failing endpoint.

## Mitigation
- If it started with a deploy: roll back first, investigate later (runbook bad-deploy-rollback).
- If one pod is bad: delete it so it is rescheduled.
- If a dependency is down: enable the fallback / circuit breaker, or turn off the feature flag.

## Remediation proposal
- Action: roll back deployment to the previous revision.
- Risk: medium. Reverts all changes in the release, including fixes.
- Rollback: re-apply the newer revision after the root cause is fixed.

## Escalation
SEV1 if more than 20% of requests fail for 5 minutes: page incident commander.
