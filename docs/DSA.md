# Data structures & algorithms

| Structure / algorithm | Location | Use | Complexity |
|---|---|---|---|
| Circular buffer | `ml_engine/features/windows.py::RingBuffer` | Per-server bounded telemetry history in the online detector | O(1) append, O(n) memory fixed |
| Sliding-window stats | `RollingStats`; `latest_features` | Rolling mean/std, z-scores, rate of change | O(1) update (running sums); O(w) for the NumPy window |
| Binary search | `TimeSeriesWindow` (`bisect`), histogram buckets in `core/observability.py` | Range queries on sorted timestamps; latency bucket lookup | O(log n) |
| Hash maps | agent rate tables, WS client registry, BM25 postings, LRU index | O(1) lookups | — |
| LRU cache + TTL | `core/structures.py::LRUCache` (OrderedDict) | Dashboard summary cache, rate-limiter buckets | O(1) get/put/evict |
| Priority queue with aging | `AgingPriorityQueue` (heap) and Redis ZSET score `priority·60 + t` | Severity-ordered tasks; a task waiting 60 s gains one level → no starvation | O(log n) push/pop |
| Directed graph | `DependencyGraph` | Service dependencies | O(V+E) memory |
| BFS | `impacted_by` | Blast radius: who depends (transitively) on a failing service, with hop distance | O(V+E) |
| DFS (iterative) | `upstream_of` | Possible upstream root causes | O(V+E) |
| Cycle detection (3-colour DFS) | `find_cycle` | Reject edges that would create cycles; show cycles in UI | O(V+E) |
| Topological sort (Kahn) | `topological_order`; `graphlib` in AI workflow | Safe startup order; agentic node execution order | O(V+E) |
| Token bucket | `TokenBucket` | Per-client rate limiting | O(1) |
| Exponential backoff + full jitter | `agent/transport/backoff.py`, worker retries | Retry scheduling without thundering herds | O(1) |
| Inverted index + BM25 | `rag_engine/retrieval/bm25.py` | Keyword retrieval | build O(T); query O(Σ postings of query terms) |
| Reciprocal Rank Fusion | `fusion.py` | Merge dense + sparse rankings | O(L) |
| String normalisation + hashing | `services/log_parsing.py` | Error-signature extraction & duplicate collapse | O(line length) |
| Run-length segmentation | `evaluation/metrics.segments` | Event-level recall & detection latency | O(n) |

Educational vs production: the graph, LRU, aging heap, BM25 and token bucket are small custom implementations
that *are* the production path (tested in `tests/unit/test_structures.py`, `test_logs_rag.py`). Where a robust
library exists and the algorithm isn't the point, the library is used (sklearn, `heapq`, `bisect`, `graphlib`,
Qdrant's HNSW index for ANN search).

## V2 bounded trend and delivery state

Timestamp regression uses at most one bounded deque of (w) pairs per metric. Appending and removing each point is amortized (O(1)). Computing the slope and fit is (O(w)) per eligible observation with (O(w)) working memory. One maximum gap ends the current window. Calibration buffers have fixed capacities and a sustained run stores at most the cutoff number of pending scores.

Redis queue claims consult one ready head per requested queue and move the selected delivery into a deadline-sorted set atomically. Reaping is bounded per sweep. The database's partial outbox indexes exclude completed and terminally failed rows from the ordinary relay search.
