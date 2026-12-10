# Runbook: systemd Service Restart Loop

## Symptoms
- `systemctl status` shows `activating (auto-restart)` repeatedly.
- Logs show the same startup error signature every few seconds.
- Process count fluctuates and PIDs change constantly.

## Investigation steps
1. `journalctl -u <service> -n 100 --no-pager` and look for the first error after start.
2. Common causes: missing configuration, port already in use (`EADDRINUSE`), failed dependency (database not reachable), permission denied on a file.
3. Check `StartLimitIntervalSec` / `StartLimitBurst`; systemd stops restarting after the burst is exceeded.

## Remediation (requires operator approval)
- Fix the configuration or dependency, then `systemctl reset-failed` and start the service.
