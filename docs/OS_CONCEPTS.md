# Operating-system concepts in OpsMind

| Concept | Where | How |
|---|---|---|
| Linux kernel interfaces | `agent/collectors/procfs.py`, `network.py::read_sysfs_net` | Parses `/proc/stat`, `/proc/meminfo`, `/proc/loadavg`; reads `/sys/class/net/<if>/{operstate,carrier,speed}` for link state; psutil for portability (macOS). Verified in a Linux container: CPU per-core, iowait and context switches come from `/proc` |
| CPU accounting | `procfs.cpu_percent_between` | Jiffy deltas: `usage = 1 − (Δidle+Δiowait)/Δtotal` per core and overall. The reader is primed at start-up so the first tick already has a delta (bug found by running the agent on Linux) |
| Virtual memory | memory collector | `MemAvailable` (not MemFree), cached/buffers, swap usage + swap-in/out rates |
| Disk I/O / file systems | disk collector | Per-mount usage (skipping pseudo-fs), read/write bytes & ops per second |
| Counters & resets | `agent/rates.py` | `Δvalue/Δt`; negative delta ⇒ counter reset ⇒ report `None`, never a bogus rate |
| Processes & lifecycle | process collector | Handles `NoSuchProcess` (exited mid-scan) and `AccessDenied`; never reads `cmdline`/`environ` |
| Process scheduling | load average + `procs_running` | Load counts runnable *and* uninterruptible (D-state) tasks — see `knowledge_base/documentation/load-average-and-iowait.md` |
| Threads | `agent/monitor.py` | collector, sender, heartbeat threads; a `ThreadPoolExecutor` runs I/O-bound collectors in parallel |
| Producer–consumer | `agent/monitor.py` | Bounded `queue.Queue` between collector and sender; on `Full` the producer spills to disk (backpressure, bounded memory) |
| Mutexes | `SQLiteBuffer`, `CounterRate`, `CpuCollector`, `LRUCache`, registry | `threading.Lock` around shared state; sqlite3 connections are not thread-safe |
| Condition variables / semaphores | `queue.Queue` internals; `asyncio.Condition` in `InMemoryTaskQueue` | Consumers sleep until notified instead of busy-waiting; the worker pool's fixed concurrency bounds parallel tasks like a counting semaphore |
| Multiprocessing / IPC | API vs `ml-worker` / `ai-worker` processes | Separate OS processes communicate through Redis (sorted-set queue + pub/sub) |
| CPU-bound work off the event loop | `asyncio.to_thread(detector.observe, …)` | Keeps the async API responsive |
| Graceful termination | agent `signal` handlers, worker `loop.add_signal_handler` | SIGTERM sets an Event; threads wake from `Event.wait`, flush the outbox, close SQLite |
| Background service | `agent/install.sh` | systemd unit with dedicated user, `NoNewPrivileges`, `ProtectSystem=strict`, `CPUQuota=10%`, `MemoryMax=128M` |
| Least privilege | agent | Runs without root; skips processes it may not inspect |

## Race conditions prevented
* Two collectors never share mutable state except via locked helpers.
* The outbox uses `INSERT OR IGNORE` keyed by `event_id`, so a retry racing a send cannot duplicate.
* The server-side `ON CONFLICT DO NOTHING` makes concurrent duplicate batches safe without application locks.
* The Redis reaper uses `ZREM`'s return value as an atomic "claim", so only one reaper requeues an expired task.
* `analyze_metrics` (stateful sliding windows) is serialised per worker with an `asyncio.Lock`; compose runs a
  single ML worker consumer so per-server order is preserved.

## Measured agent overhead
See `docs/BENCHMARKS.md` (≈1.9 % of one core, ≈39 MiB RSS on a 16-thread macOS laptop with ~835 processes).
