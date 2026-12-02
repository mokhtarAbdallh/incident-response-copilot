# Bad deploy: roll back a release

Runbook ID: bad-deploy-rollback | Area: release management | Default severity: depends on impact

## Symptoms
- Errors, latency, or crashes start within minutes of a deployment or config change.
- Only pods with the new version are failing (canary or partial rollout).
- Health checks fail on new pods; rollout is stuck or progressing very slowly.

## Likely causes
- Code regression not caught by tests.
- Config, environment variable, or feature flag change shipped with the release.
- Incompatible database migration or API contract change between services.

## Diagnosis
1. Line up the incident start with `kubectl rollout history deploy/<name>` and the CI/CD log.
2. Compare error rate of new pods vs old pods (label by version or image tag).
3. Check whether the release included a database migration (rollback may need a down-migration).
4. Read the release diff for risky changes.

## Mitigation
- Roll back first, debug later: `kubectl rollout undo deploy/<name>` (or `helm rollback <release> <revision>`, or redeploy the previous tag in Argo CD).
- Pause the rollout: `kubectl rollout pause deploy/<name>` if it is still in progress.
- Turn off the new feature flag if the change is behind one.

## Remediation proposal
- Action: roll back deployment to the previous revision.
- Risk: medium. If the release ran a non-backward-compatible migration, the old version may fail too.
- Rollback: re-deploy the new revision after the fix (roll forward).

## Escalation
Notify the team that owns the release and block further deploys until the cause is known.
