# Memory leak (slow memory growth)

Runbook ID: memory-leak | Area: application | Default severity: SEV3 (SEV2 when close to the limit)

## Symptoms
- Memory usage climbs steadily for hours or days and never comes back down, even when traffic drops at night.
- Saw-tooth pattern: memory grows, pod restarts (often OOMKilled), memory resets, grows again.
- Anomaly detector reports a **drift** on memory, not a spike.
- GC runs more often and latency slowly gets worse as the heap fills.

## Likely causes
- Caches without a size limit or TTL (unbounded maps, memoization).
- Event listeners, goroutines or threads that are created and never stopped.
- Connections or file handles not closed.
- A library upgrade with a known leak.

## Diagnosis
1. Plot `container_memory_working_set_bytes` over 7 days: look for steady growth that ignores the daily traffic pattern.
2. Compare the growth start with deploy history and dependency upgrades.
3. Take two heap dumps / heap profiles some hours apart and diff them (pprof, jmap, tracemalloc, heapdump).
4. Check goroutine / thread counts and open file descriptors over time.

## Mitigation
- Schedule a rolling restart before memory reaches the limit (buys time, not a fix).
- Roll back the release that introduced the leak, if identified.
- Put a max size / TTL on the suspected cache.

## Remediation proposal
- Action: rolling restart of the deployment (`kubectl rollout restart deploy/<name>`).
- Risk: low. Pods restart one by one; cached data is lost.
- Rollback: not needed; memory will grow back until the leak is fixed.

## Escalation
Open a ticket for the owning team; page only if OOM kills start (see runbook oomkilled-pod).
