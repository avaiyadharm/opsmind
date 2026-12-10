import pytest
from app.core.structures import AgingPriorityQueue, CycleError, DependencyGraph, LRUCache, TokenBucket

from ml_engine.features.windows import RingBuffer, RollingStats, TimeSeriesWindow


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_lru_eviction_and_ttl():
    clk = Clock()
    c = LRUCache(2, ttl_seconds=10, clock=clk)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1  # a becomes MRU
    c.put("c", 3)  # evicts b
    assert c.get("b") is None and c.get("a") == 1
    clk.t = 11
    assert c.get("a") is None  # expired
    c.put("srv:1", 1)
    c.put("srv:2", 2)
    c.invalidate(prefix="srv:")
    assert len(c) == 0


def test_priority_queue_orders_and_prevents_starvation():
    clk = Clock()
    q = AgingPriorityQueue(aging_rate=1 / 60, clock=clk)
    q.push("low-old", 4)
    clk.t = 30
    q.push("critical", 0)
    q.push("medium", 2)
    assert [q.pop(), q.pop(), q.pop()] == ["critical", "medium", "low-old"]
    q.push("low-very-old", 4)
    clk.t = 30 + 5 * 60  # waited 5 minutes -> 5 levels of aging
    q.push("critical-new", 0)
    assert q.pop() == "low-very-old"  # aged past a fresh critical task: no starvation


def test_dependency_graph_bfs_dfs_topo_cycle():
    g = DependencyGraph()
    for a, b in [("web", "api"), ("api", "db"), ("api", "cache"), ("worker", "db")]:
        g.add_edge(a, b)
    assert g.impacted_by("db") == {"api": 1, "worker": 1, "web": 2}
    assert set(g.upstream_of("web")) == {"api", "db", "cache"}
    order = g.topological_order()
    assert order.index("db") < order.index("api") < order.index("web")
    assert g.find_cycle() is None
    g.add_edge("db", "web")
    cyc = g.find_cycle()
    assert cyc[0] == cyc[-1] and set(cyc) == {"web", "api", "db"}
    with pytest.raises(CycleError):
        g.topological_order()
    assert set(g.impacted_by("db")) == {"api", "worker", "web"}  # BFS terminates despite the cycle


def test_ring_buffer_and_rolling_stats():
    rb = RingBuffer(3)
    assert [rb.append(i) for i in range(5)] == [None, None, None, 0, 1]
    assert rb.to_list() == [2, 3, 4] and rb[-1] == 4 and rb[0] == 2
    rs = RollingStats(3)
    for x in (1, 2, 3, 10):
        rs.push(x)
    assert rs.mean == pytest.approx(5.0) and rs.std == pytest.approx(4.3589, abs=1e-3)


def test_time_series_window_binary_search():
    w = TimeSeriesWindow()
    for t in (5, 1, 3, 4, 2):  # out of order
        w.add(t, t * 10)
    assert w.range(2, 4) == [(2, 20), (3, 30), (4, 40)]


def test_token_bucket():
    clk = Clock()
    b = TokenBucket(rate=1, burst=2, clock=clk)
    assert b.allow() and b.allow() and not b.allow()
    clk.t = 1.0
    assert b.allow()
