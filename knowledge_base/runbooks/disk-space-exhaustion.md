# Runbook: Disk Space Exhaustion

## Symptoms
- Filesystem usage above 90% or growing quickly.
- Applications fail with `No space left on device` (ENOSPC).
- Databases refuse writes or crash during checkpoints.

## Possible causes
- Log files growing without rotation (check /var/log and application log directories).
- Database WAL or binary logs accumulating because replication or archiving is stuck.
- Large core dumps or temporary files left behind.
- Inode exhaustion: `df -i` shows 100% even though bytes are free (many small files).
- Deleted files still held open by a process: space is not released until the process closes them (`lsof +L1`).

## Investigation steps
1. `df -h` and `df -i` to distinguish bytes from inodes.
2. `du -xh --max-depth=1 / | sort -h` to locate large directories.
3. Check logrotate configuration and whether rotation is running.
4. For PostgreSQL, check `pg_wal` size and replication slot lag.

## Remediation (requires operator approval)
- Compress or archive old logs; fix rotation.
- Remove stale replication slots only after confirming they are unused.
- Extend the volume if growth is legitimate.
