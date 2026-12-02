# Redis memory full / cache evictions

Runbook ID: redis-cache-eviction | Area: cache | Default severity: SEV3

## Symptoms
- Cache hit rate drops sharply; database load and request latency go up at the same time.
- Redis `evicted_keys` counter increases quickly; `used_memory` is at `maxmemory`.
- Errors: `OOM command not allowed when used memory > 'maxmemory'` (when policy is `noeviction`).

## Likely causes
- Data set grew larger than `maxmemory`.
- Keys written without TTL, so nothing expires.
- A new feature caching large values (whole pages, big JSON blobs).
- Eviction policy is `noeviction`, so writes fail instead of evicting.

## Diagnosis
1. `redis-cli INFO memory` (used_memory, maxmemory, maxmemory_policy) and `INFO stats` (evicted_keys, keyspace_hits, keyspace_misses).
2. `redis-cli --bigkeys` to find large keys.
3. Check the share of keys without TTL with a sampled `SCAN` + `TTL`.
4. Compare the hit-rate drop with recent deploys.

## Mitigation
- Increase `maxmemory` or move to a bigger instance.
- Set eviction policy to `allkeys-lru` for a pure cache.
- Add TTLs to the keys written by the new feature; delete the big keys if safe.

## Remediation proposal
- Action: set `maxmemory-policy allkeys-lru` and raise maxmemory by 25%.
- Risk: low for a pure cache; dangerous if Redis also stores data that must not be evicted (sessions, queues).
- Rollback: `CONFIG SET maxmemory-policy <previous>` and previous maxmemory.

## Escalation
Page the owning team if database CPU goes above 80% because of cache misses.
