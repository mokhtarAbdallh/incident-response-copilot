# DNS resolution failures

Runbook ID: dns-resolution-failure | Area: networking | Default severity: SEV2

## Symptoms
- Errors: `no such host`, `getaddrinfo ENOTFOUND`, `Temporary failure in name resolution`, `NXDOMAIN`, `i/o timeout` on port 53.
- Many services fail calls to other services at the same time, but the services themselves are healthy.
- CoreDNS pods show high CPU, restarts, or `SERVFAIL` in their logs.

## Likely causes
- CoreDNS overloaded (too few replicas for the cluster size) or crashing.
- Conntrack table full on nodes, dropping UDP DNS packets.
- `ndots:5` default causing many extra lookups for external names.
- A change to a DNS record, a deleted Service, or an upstream resolver outage.

## Diagnosis
1. From a debug pod: `nslookup <service>.<ns>.svc.cluster.local` and `nslookup example.com`.
2. `kubectl -n kube-system get pods -l k8s-app=kube-dns` and check their logs and restarts.
3. Check CoreDNS metrics: request rate, `coredns_dns_responses_total{rcode="SERVFAIL"}`, latency.
4. On nodes: `conntrack -S` for insert failures / drops.

## Mitigation
- Scale CoreDNS: `kubectl -n kube-system scale deploy/coredns --replicas=<n+2>`.
- Enable NodeLocal DNSCache to reduce load and conntrack pressure.
- Use fully qualified names (trailing dot) or lower `ndots` for external calls.

## Remediation proposal
- Action: scale CoreDNS by +2 replicas.
- Risk: low.
- Rollback: scale back to the original replica count.

## Escalation
Page the platform team if cluster-internal names fail to resolve for more than 5 minutes.
