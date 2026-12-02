# Database connection pool exhaustion

Runbook ID: db-connection-exhaustion | Area: database | Default severity: SEV2

## Symptoms
- Application logs: `FATAL: sorry, too many clients already`, `remaining connection slots are reserved for non-replication superuser connections`, or `timeout acquiring connection from pool`.
- Requests that touch the database hang, then fail; latency and 5xx rise together.
- `pg_stat_activity` shows connections near `max_connections`, many `idle in transaction`.

## Likely causes
- More app replicas were added; each replica opens its own pool (replicas x pool size > max_connections).
- Connection leak: code paths that do not return connections to the pool.
- Long-running queries or locks keep connections busy.
- No connection pooler (PgBouncer) in front of Postgres.

## Diagnosis
1. `SELECT count(*), state FROM pg_stat_activity GROUP BY state;`
2. Compare with `SHOW max_connections;`.
3. Find long transactions: `SELECT pid, now() - xact_start, query FROM pg_stat_activity ORDER BY 2 DESC;`
4. Check for lock waits: `pg_locks` joined with `pg_stat_activity`.
5. Check if replica count or pool size changed recently.

## Mitigation
- Terminate stuck `idle in transaction` sessions older than 10 minutes with `pg_terminate_backend(pid)`.
- Reduce pool size per replica, or scale the app down to the previous replica count.
- Put PgBouncer in transaction pooling mode in front of the database.

## Remediation proposal
- Action: terminate idle-in-transaction sessions older than 10 minutes.
- Risk: medium. Their transactions roll back; clients see errors for those requests.
- Rollback: not reversible; sessions reconnect automatically.

## Escalation
Page the DBA on-call if connections stay above 90% of max_connections after mitigation.
