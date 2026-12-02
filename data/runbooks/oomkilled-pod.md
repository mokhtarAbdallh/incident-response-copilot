# Pod OOMKilled (out of memory)

Runbook ID: oomkilled-pod | Area: kubernetes | Default severity: SEV2

## Symptoms
- `kubectl get pods` shows restarts; `kubectl describe pod` shows `Last State: Terminated, Reason: OOMKilled, Exit Code: 137`.
- Memory usage climbs to the container limit, then drops to zero when the container is killed.
- Alert: `KubePodOOMKilled` or `ContainerMemoryNearLimit`.
- Short bursts of 502/503 errors while the pod restarts.

## Likely causes
- Memory limit too low for the real working set (new feature, bigger payloads).
- A single large request: loading a whole file or result set into memory.
- A memory leak (memory grows slowly until the limit; see runbook memory-leak).
- JVM / runtime heap configured larger than the container limit.

## Diagnosis
1. `kubectl describe pod <pod>` and confirm `OOMKilled` with exit code 137.
2. Plot `container_memory_working_set_bytes` against the limit for the last 24 h.
   - Sudden jump to the limit -> large request or traffic spike.
   - Slow steady climb over hours -> leak.
3. Check if the kill matches a deploy or a specific endpoint in the logs.
4. For the JVM check `-Xmx` vs the container limit; for Node check `--max-old-space-size`.

## Mitigation
- Raise the memory limit (and request) by 25-50% to stop the crash loop.
- If a leak: schedule a rolling restart before the limit is hit while the fix is prepared.
- Reject or stream oversized requests instead of buffering them.

## Remediation proposal
- Action: raise memory limit of deployment from X to 1.5X via a patch.
- Risk: medium. Pods reschedule; nodes may not have room (pods stay Pending).
- Rollback: revert the patch (`kubectl rollout undo deploy/<name>`).

## Escalation
Page the service owner if OOM kills continue after raising the limit once.
