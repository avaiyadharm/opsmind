# Runbook: HTTP 502 Bad Gateway from Nginx

## Symptoms
- Nginx error log contains `upstream prematurely closed connection` or `connect() failed (111: Connection refused) while connecting to upstream`.
- Clients receive HTTP 502 responses.

## Possible causes
- The upstream application crashed or is restarting (check for a restart loop).
- The upstream is overloaded and its listen backlog is full.
- Upstream timeouts shorter than the request duration.
- Wrong upstream address after a deployment.

## Investigation steps
1. Check the upstream service status: `systemctl status <service>` and its logs.
2. Check whether the upstream process was killed by the OOM killer.
3. Compare 502 rate with CPU and memory of the upstream host.
4. Verify `proxy_read_timeout` against observed request latency.
