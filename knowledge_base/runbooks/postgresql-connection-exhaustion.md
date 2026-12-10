# Runbook: PostgreSQL Connection Exhaustion

## Symptoms
- Application logs show `FATAL: sorry, too many clients already` or `remaining connection slots are reserved`.
- Requests fail intermittently while database CPU may look normal.

## Background
PostgreSQL forks one backend process per connection; `max_connections` bounds them. Each connection consumes memory (work_mem per sort/hash operation), so raising the limit is not free.

## Investigation steps
1. `SELECT count(*), state FROM pg_stat_activity GROUP BY state;` — many `idle in transaction` sessions indicate leaked transactions.
2. Check application connection pool sizes multiplied by the number of instances.
3. Look for long-running queries holding locks: `SELECT pid, now()-xact_start, query FROM pg_stat_activity ORDER BY 2 DESC;`.

## Remediation (requires operator approval)
- Introduce a connection pooler such as PgBouncer in transaction mode.
- Fix code paths that leave transactions open.
- Set `idle_in_transaction_session_timeout`.
