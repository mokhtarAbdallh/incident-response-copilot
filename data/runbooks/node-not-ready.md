# Kubernetes node NotReady

Runbook ID: node-not-ready | Area: kubernetes / infrastructure | Default severity: SEV2

## Symptoms
- `kubectl get nodes` shows a node in `NotReady` state.
- Alert: `KubeNodeNotReady` or `KubeNodeUnreachable`.
- Pods on that node show `Unknown` or `Terminating`, and are rescheduled after the eviction timeout (about 5 minutes).
- Metrics from that node stop arriving.

## Likely causes
- kubelet crashed or cannot reach the API server.
- Node under memory or disk pressure (see runbook disk-full).
- Network problem between the node and the control plane.
- The underlying VM was stopped, rebooted, or terminated (spot instance reclaimed).

## Diagnosis
1. `kubectl describe node <node>`: read the Conditions and recent events.
2. Check the cloud console: is the VM running? Spot interruption notice?
3. SSH to the node (if reachable): `systemctl status kubelet` and `journalctl -u kubelet -n 200`.
4. Check `MemoryPressure`, `DiskPressure`, `PIDPressure` conditions.

## Mitigation
- Cordon and drain the node: `kubectl cordon <node>` then `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data`.
- Restart kubelet if the VM is healthy.
- Replace the node (delete the VM; the node group / autoscaler creates a new one).

## Remediation proposal
- Action: cordon and drain the NotReady node, let the autoscaler replace it.
- Risk: medium. Pods move to other nodes; cluster needs spare capacity; PodDisruptionBudgets may block the drain.
- Rollback: `kubectl uncordon <node>` if the node recovers.

## Escalation
Page the platform team if more than one node is NotReady at the same time (possible zone outage).
