# Runbook: Network Throughput Anomaly

## Symptoms
- Received or sent bytes per second increase sharply (10x or more over baseline).
- Packet drops (`dropin`/`dropout`) or interface errors increase.
- Latency to dependent services increases.

## Possible causes
- Traffic surge from legitimate users (marketing event, retries from clients).
- Retry storms: a failing downstream dependency causes clients to retry aggressively.
- Large data transfers: backups, replication catch-up, cache warm-up.
- Abusive traffic or a misbehaving client.

## Investigation steps
1. Determine direction: inbound (recv) vs outbound (sent).
2. Check connection counts per remote address with `ss -tan state established | awk '{print $5}' | sort | uniq -c | sort -rn | head`.
3. Check interface errors and drops in `/proc/net/dev` or `ip -s link`.
4. Correlate with application logs for timeouts and retries (e.g. `ECONNRESET`, `ETIMEDOUT`).
5. Check whether a backup or replication job started at the same time.

## Remediation (requires operator approval)
- Apply rate limiting at the load balancer for abusive clients.
- Add exponential backoff with jitter to clients causing retry storms.
- Reschedule bulk transfers outside peak hours.
