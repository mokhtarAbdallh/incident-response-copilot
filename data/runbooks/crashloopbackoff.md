# Pod in CrashLoopBackOff

Runbook ID: crashloopbackoff | Area: kubernetes | Default severity: SEV2

## Symptoms
- `kubectl get pods` shows `CrashLoopBackOff` and a growing RESTARTS count.
- The container starts, exits within seconds, and Kubernetes waits longer before each retry.
- Deployment rollout is stuck: `Waiting for deployment "x" rollout to finish`.

## Likely causes
- Application error at startup: missing environment variable, bad config, failed migration.
- Missing secret or configmap, or wrong key name in it.
- Liveness probe too strict: the app is killed before it finishes starting.
- Dependency not reachable at startup (database, message broker) and the app exits instead of retrying.
- Wrong image tag or architecture (`exec format error`).

## Diagnosis
1. `kubectl logs <pod> --previous` to read the logs of the crashed container.
2. `kubectl describe pod <pod>`: check exit code, events, probe failures.
   - Exit code 1: app error. 137: killed (OOM or probe). 139: segfault.
3. Check that referenced secrets and configmaps exist and have the right keys.
4. Compare the pod spec with the last working revision.

## Mitigation
- Roll back to the last working revision: `kubectl rollout undo deploy/<name>`.
- Fix the missing config or secret, then restart.
- Relax the liveness probe (`initialDelaySeconds`, or add a `startupProbe`).

## Remediation proposal
- Action: roll back deployment to the previous revision.
- Risk: low if the previous revision was healthy; config changes outside the image are not rolled back.
- Rollback: `kubectl rollout undo` again to return to the new revision.

## Escalation
Page the service owner if no previous revision is healthy.
