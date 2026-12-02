# Disk full / no space left on device

Runbook ID: disk-full | Area: infrastructure | Default severity: SEV2 (SEV1 for databases)

## Symptoms
- Errors: `No space left on device`, `ENOSPC`, `could not extend file`, writes failing.
- Alert: `NodeFilesystemSpaceFillingUp` or `NodeFilesystemAlmostOutOfSpace` (disk > 90%).
- Kubernetes evicts pods with reason `DiskPressure`; node condition `DiskPressure=True`.
- Databases switch to read-only or crash when the volume fills.

## Likely causes
- Log files growing without rotation; debug logging left on.
- Container images and stopped containers piling up on the node.
- Database WAL / binlog not cleaned up (replication slot stuck, backups failing).
- A persistent volume sized too small for data growth.

## Diagnosis
1. `df -h` to see which filesystem is full; `df -i` for inode exhaustion.
2. `du -xh / --max-depth=2 | sort -h | tail` to find the big directories.
3. For Postgres: check `pg_replication_slots` for inactive slots holding WAL.
4. On Kubernetes nodes: `crictl images` and `crictl ps -a` for unused images and containers.

## Mitigation
- Delete or compress old logs; truncate (do not delete) files still held open by a process.
- `crictl rmi --prune` to remove unused images on the node.
- Expand the persistent volume (if the storage class allows volume expansion).
- Drop an inactive replication slot only after confirming the replica is gone.

## Remediation proposal
- Action: expand the volume by 50% and prune unused container images.
- Risk: low for pruning; volume expansion is usually online but cannot be shrunk later.
- Rollback: none for expansion; pruned images are pulled again on demand.

## Escalation
SEV1 if a database volume is above 95%: page DBA and storage owners immediately.
