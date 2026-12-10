"""Core data structures used by the backend. Complexities are documented per method.

Educational implementations are used where they *are* the production path (they're
small, tested, and dependency-free). See docs/DSA.md for discussion.
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Hashable, Iterator
from typing import Any, Generic, TypeVar, cast

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


# --------------------------------------------------------------------------- LRU
class LRUCache(Generic[K, V]):
    """LRU cache with per-entry TTL.

    OrderedDict = hash map + doubly linked list => get/put/evict are O(1).
    Thread-safe via a mutex (used from both the event loop and worker threads).
    """

    def __init__(self, capacity: int = 1024, ttl_seconds: float | None = None, clock=time.monotonic) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be > 0")
        self.capacity, self.ttl = capacity, ttl_seconds
        self._data: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()
        self._clock = clock
        self.hits = self.misses = 0

    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            item = self._data.get(key)
            if item is None:
                self.misses += 1
                return default
            ts, value = item
            if self.ttl is not None and self._clock() - ts > self.ttl:
                del self._data[key]
                self.misses += 1
                return default
            self._data.move_to_end(key)  # mark most-recently-used
            self.hits += 1
            return value

    def put(self, key: K, value: V) -> None:
        with self._lock:
            self._data[key] = (self._clock(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.capacity:
                self._data.popitem(last=False)  # evict least-recently-used

    def invalidate(self, key: K | None = None, prefix: str | None = None) -> None:
        with self._lock:
            if key is None and prefix is None:
                self._data.clear()
            elif key is not None:
                self._data.pop(key, None)
            else:
                pref = prefix or ""
                for k in list(self._data):
                    if isinstance(k, str) and k.startswith(pref):
                        del self._data[cast(K, k)]

    def __len__(self) -> int:
        return len(self._data)


# ------------------------------------------------------------- priority w/ aging
class AgingPriorityQueue(Generic[V]):
    """Min-heap priority queue with *aging* to prevent starvation.

    effective_priority = base_priority - aging_rate * seconds_waited

    Lower = more urgent (0 = critical). Because aging changes priorities over time we
    cannot rely on the heap invariant for stale entries; we use the standard trick of
    storing the *enqueue time* and computing the key lazily: since every waiting item
    ages at the same rate, relative order between two items only changes by their
    base priority and enqueue time, i.e. key = base - rate*(now - t) ranks identically
    to key' = base + rate*t (the ``now`` term is common). So a plain heap on
    ``base + rate*t`` is exact and push/pop stay O(log n).
    A FIFO counter breaks ties for equal keys (stable ordering).
    """

    def __init__(self, aging_rate: float = 1.0 / 60, clock=time.monotonic) -> None:
        self.aging_rate = aging_rate  # 1 priority level per minute waited
        self._heap: list[tuple[float, int, V]] = []
        self._counter = itertools.count()
        self._clock = clock

    def push(self, item: V, priority: float) -> None:
        key = priority + self.aging_rate * self._clock()
        heapq.heappush(self._heap, (key, next(self._counter), item))

    def pop(self) -> V:
        return heapq.heappop(self._heap)[2]

    def peek(self) -> V:
        return self._heap[0][2]

    def __len__(self) -> int:
        return len(self._heap)


# ----------------------------------------------------------------- dependency graph
class CycleError(ValueError):
    def __init__(self, cycle: list[str]) -> None:
        super().__init__(f"dependency cycle: {' -> '.join(cycle)}")
        self.cycle = cycle


class DependencyGraph:
    """Directed graph, edge ``a -> b`` means *a depends on b*.

    Adjacency lists in both directions (hash map of sets) so we can ask
    "what does X depend on" and "who depends on X" in O(deg).
    """

    def __init__(self) -> None:
        self.out: dict[str, set[str]] = {}
        self.inc: dict[str, set[str]] = {}

    def add_node(self, n: str) -> None:
        self.out.setdefault(n, set())
        self.inc.setdefault(n, set())

    def add_edge(self, a: str, b: str) -> None:
        self.add_node(a)
        self.add_node(b)
        self.out[a].add(b)
        self.inc[b].add(a)

    @property
    def nodes(self) -> list[str]:
        return list(self.out)

    def impacted_by(self, failed: str, max_depth: int | None = None) -> dict[str, int]:
        """BFS over *reverse* edges: every service that (transitively) depends on
        ``failed``, with hop distance. O(V + E). The visited set makes it cycle-safe."""
        if failed not in self.inc:
            return {}
        dist = {failed: 0}
        q = deque([failed])
        while q:
            cur = q.popleft()
            if max_depth is not None and dist[cur] >= max_depth:
                continue
            for parent in self.inc[cur]:
                if parent not in dist:
                    dist[parent] = dist[cur] + 1
                    q.append(parent)
        dist.pop(failed)
        return dist

    def upstream_of(self, node: str) -> list[str]:
        """DFS over forward edges: everything ``node`` depends on (possible root causes).
        Iterative to avoid recursion limits. O(V + E)."""
        seen: set[str] = set()
        order: list[str] = []
        stack = list(self.out.get(node, ()))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == node:
                continue
            seen.add(cur)
            order.append(cur)
            stack.extend(self.out.get(cur, ()))
        return order

    def find_cycle(self) -> list[str] | None:
        """3-colour iterative DFS. A back edge to a GREY node closes a cycle; the
        current DFS path (the explicit stack) gives its members. O(V + E)."""
        WHITE, GREY, BLACK = 0, 1, 2
        color = dict.fromkeys(self.out, WHITE)
        for start in sorted(self.out):
            if color[start] != WHITE:
                continue
            color[start] = GREY
            stack: list[tuple[str, Iterator[str]]] = [(start, iter(sorted(self.out[start])))]
            while stack:
                node, it = stack[-1]
                nxt = next(it, None)
                if nxt is None:
                    color[node] = BLACK
                    stack.pop()
                elif color[nxt] == GREY:
                    path = [n for n, _ in stack]
                    return path[path.index(nxt):] + [nxt]
                elif color[nxt] == WHITE:
                    color[nxt] = GREY
                    stack.append((nxt, iter(sorted(self.out[nxt]))))
        return None

    def topological_order(self) -> list[str]:
        """Kahn's algorithm: dependencies first. O(V + E). Raises CycleError."""
        indeg = {n: len(self.out[n]) for n in self.out}  # number of deps not yet emitted
        ready = deque(sorted(n for n, d in indeg.items() if d == 0))
        order: list[str] = []
        while ready:
            n = ready.popleft()
            order.append(n)
            for dependant in sorted(self.inc[n]):
                indeg[dependant] -= 1
                if indeg[dependant] == 0:
                    ready.append(dependant)
        if len(order) != len(self.out):
            raise CycleError(self.find_cycle() or ["<unknown>"])
        return order

    def to_dict(self) -> dict[str, Any]:
        return {"nodes": self.nodes, "edges": [[a, b] for a, bs in self.out.items() for b in sorted(bs)]}


# ------------------------------------------------------------ token bucket
class TokenBucket:
    """Rate limiter: capacity ``burst``, refill ``rate`` tokens/s. O(1) per call."""

    def __init__(self, rate: float, burst: float, clock=time.monotonic) -> None:
        self.rate, self.burst = rate, burst
        self.tokens = burst
        self.ts = clock()
        self._clock = clock

    def allow(self, cost: float = 1.0) -> bool:
        now = self._clock()
        self.tokens = min(self.burst, self.tokens + (now - self.ts) * self.rate)
        self.ts = now
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False
