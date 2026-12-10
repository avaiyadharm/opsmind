# Redis Memory Usage and Eviction

Redis keeps the full dataset in memory. When `used_memory` reaches `maxmemory`, the configured `maxmemory-policy` decides what happens: `noeviction` returns `OOM command not allowed when used memory > 'maxmemory'` errors to clients, while `allkeys-lru` evicts least-recently-used keys.

## Investigation
- `INFO memory` shows `used_memory`, `used_memory_rss` and `mem_fragmentation_ratio`. A ratio well above 1.5 indicates fragmentation.
- `INFO stats` shows `evicted_keys` and `expired_keys`.
- Big keys can be found with `redis-cli --bigkeys`.

## Common causes of memory growth
- Keys written without TTL.
- Unbounded lists or streams used as queues where consumers fell behind.
