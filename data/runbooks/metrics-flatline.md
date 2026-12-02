# Metrics flatline / monitoring gap

Runbook ID: metrics-flatline | Area: observability | Default severity: SEV3 (SEV2 if alerting is blind for a critical service)

## Symptoms
- A metric stays at exactly the same value for a long time (a perfectly flat line), which real traffic never does.
- Anomaly detector reports a **flatline** on a metric.
- Prometheus target shows `DOWN`, or `up == 0`, or the alert `TargetDown` / `PrometheusTargetMissing`.
- Dashboards show "No data" gaps, or a stale value repeated.

## Likely causes
- The metrics exporter or sidecar hung or crashed, so the last value is repeated (stale).
- Scrape failing: network policy, wrong port, TLS error, or auth change.
- Prometheus itself overloaded (scrape timeouts, high cardinality).
- The application stopped processing (a stuck worker can also produce a flat counter).

## Diagnosis
1. Open Prometheus Targets page; check the target state and last scrape error.
2. `curl http://<pod-ip>:<port>/metrics` from inside the cluster to see if the endpoint answers.
3. Check if the service itself is healthy (requests, logs): monitoring problem or real outage?
4. Check Prometheus resource usage and `prometheus_target_scrapes_exceeded_sample_limit_total`.

## Mitigation
- Restart the exporter / sidecar container.
- Fix the scrape config or network policy that blocks the scrape.
- If the app is stuck, treat it as an outage: restart the pods.

## Remediation proposal
- Action: restart the pod that hosts the stuck exporter.
- Risk: low. Brief gap in metrics; if the app shares the pod, it restarts too.
- Rollback: not needed.

## Escalation
Page the observability team if more than 10% of targets are down at once.
