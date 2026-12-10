"""System benchmarks against a running stack (designed for the Docker Compose deployment).

    python scripts/bench_system.py --creds .demo-credentials [--api http://localhost:8000]

1. WebSocket fan-out: N authenticated clients on /ws/live while agents stream telemetry;
   delivery latency = receive time − server event timestamp.
2. Incident pipeline latency: a virtual agent injects a CPU spike; time from the confirming
   ingest to the incident.created event and to incident.diagnosed (AI worker done).
3. Read-query latency: p50/p95 of dashboard/history/logs/incidents endpoints.
4. Worker throughput: burst of analysis work from many servers; tasks/s until the queue drains.
Results -> reports/system_benchmarks.json. Every number is measured, nothing is estimated.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from simulate import VirtualAgent  # noqa: E402

from ml_engine.synthetic import GeneratorConfig, ServerProfile, TelemetryGenerator  # noqa: E402

COLS = ("cpu_usage", "memory_usage", "disk_usage", "network_sent_rate", "network_recv_rate", "load_avg_1", "process_count")


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * (len(xs) - 1)))], 2)


def make_agent(name: str, seed: int) -> VirtualAgent:
    p = ServerProfile(name, 8, 25, 45, 50, 200_000, 300)
    df = TelemetryGenerator(GeneratorConfig(seed=seed)).normal(p, 3000)
    import random

    return VirtualAgent(p, {k: df[k].to_numpy() for k in COLS}, rng=random.Random(seed))


class Bench:
    def __init__(self, api: str, creds: dict) -> None:
        self.api, self.creds = api.rstrip("/"), creds
        self.http = httpx.AsyncClient(base_url=self.api, timeout=60, limits=httpx.Limits(max_connections=200))
        self.token = ""

    async def login(self) -> None:
        r = await self.http.post("/api/v1/auth/login", json={"email": "admin@opsmind.local", "password": self.creds["admin_password"]})
        r.raise_for_status()
        self.token = r.json()["access_token"]

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    async def register(self, name: str) -> dict:
        r = await self.http.post("/api/v1/agents/register", json={
            "enrollment_key": self.creds["enrollment_key"], "hostname": name, "machine_id": f"bench-{name}",
            "simulated": True, "operating_system": "Linux (benchmark)"})
        r.raise_for_status()
        d = r.json()
        return {"Authorization": f"Agent {d['agent_id']}:{d['token']}", "server_id": d["server_id"]}

    retries = 0

    async def send(self, auth: dict, events: list[dict]) -> httpx.Response:
        # Same policy as the real agent: transport errors are retried (safe: event_id is idempotent).
        for attempt in range(3):
            try:
                return await self.http.post("/api/v1/metrics/batch", json={"events": events},
                                            headers={"Authorization": auth["Authorization"]})
            except httpx.TransportError:
                if attempt == 2:
                    raise
                Bench.retries += 1
                await asyncio.sleep(0.2 * (attempt + 1))
        raise RuntimeError("unreachable")

    # ---------------------------------------------------------------- 1. WebSocket fan-out
    async def ws_fanout(self, clients: int, agents: int = 20, seconds: int = 30) -> dict:
        ws_url = self.api.replace("http", "ws", 1) + "/ws/live"
        lat: list[float] = []
        received = [0] * clients
        connected = 0
        stop = asyncio.Event()

        async def client(i: int) -> None:
            nonlocal connected
            async with websockets.connect(ws_url, max_queue=None, open_timeout=30) as ws:
                await ws.send(json.dumps({"type": "auth", "token": self.token}))
                assert json.loads(await ws.recv())["type"] == "ready"
                await ws.send(json.dumps({"type": "subscribe", "channels": ["metrics"]}))
                connected += 1
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), 1.0)
                    except TimeoutError:
                        continue
                    msg = json.loads(raw)
                    if msg.get("type") == "metrics.ingested" and str(msg["data"].get("hostname", "")).startswith("wsbench-"):
                        received[i] += 1
                        lat.append((time.time() - datetime.fromisoformat(msg["ts"]).timestamp()) * 1000)

        tasks = [asyncio.create_task(client(i)) for i in range(clients)]
        t0 = time.monotonic()
        while connected < clients and time.monotonic() - t0 < 60:
            await asyncio.sleep(0.2)
        auths = await asyncio.gather(*(self.register(f"wsbench-{i:03d}") for i in range(agents)))
        ags = [make_agent(f"wsbench-{i:03d}", 50 + i) for i in range(agents)]
        sent = 0
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            now = datetime.now(timezone.utc)
            await asyncio.gather(*(self.send(a, [ag.next_event(now)]) for a, ag in zip(auths, ags, strict=False)))
            sent += agents
            await asyncio.sleep(1.0)
        await asyncio.sleep(2)
        stop.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        expected = sent * clients
        return {"clients": clients, "connected": connected, "agents": agents, "events_sent": sent,
                "deliveries_expected": expected, "deliveries_received": sum(received),
                "delivery_ratio": round(sum(received) / expected, 4) if expected else None,
                "latency_ms_p50": pct(lat, 0.5), "latency_ms_p95": pct(lat, 0.95), "latency_ms_max": pct(lat, 1.0)}

    # ---------------------------------------------------------------- 2. incident latency
    async def incident_latency(self, runs: int = 3) -> dict:
        ws_url = self.api.replace("http", "ws", 1) + "/ws/live"
        out = []
        for run in range(runs):
            name = f"latbench-{uuid.uuid4().hex[:6]}"
            auth = await self.register(name)
            ag = make_agent(name, 900 + run)
            start = datetime.now(timezone.utc) - timedelta(seconds=5 * 80)
            # 80 normal samples of history (past timestamps) to warm the detector windows
            await self.send(auth, [ag.next_event(start + timedelta(seconds=5 * i)) for i in range(80)])
            await asyncio.sleep(3)
            created = diagnosed = None
            inc_id = None
            async with websockets.connect(ws_url, max_queue=None) as ws:
                await ws.send(json.dumps({"type": "auth", "token": self.token}))
                await ws.recv()
                ag.start("cpu_spike", 30)
                t_send = []
                for _ in range(30):
                    t_send.append(time.time())
                    await self.send(auth, [ag.next_event(datetime.now(timezone.utc))])
                    deadline = time.time() + 1.0
                    while time.time() < deadline and diagnosed is None:
                        try:
                            msg = json.loads(await asyncio.wait_for(ws.recv(), max(0.01, deadline - time.time())))
                        except TimeoutError:
                            break
                        data = msg.get("data", {})
                        if msg.get("type") == "incident.created" and data.get("server_id") == auth["server_id"] and created is None:
                            created, inc_id = time.time(), data.get("id")
                        elif msg.get("type") == "incident.diagnosed" and inc_id and data.get("id") == inc_id:
                            diagnosed = time.time()
                    if diagnosed:
                        break
            # the 2nd anomalous sample confirms (debounce=2); latency measured from that send
            confirm_sent = t_send[1] if len(t_send) > 1 else t_send[0]
            out.append({"server": name, "created_after_confirming_ingest_ms": round((created - confirm_sent) * 1000, 1) if created else None,
                        "diagnosed_after_created_ms": round((diagnosed - created) * 1000, 1) if created and diagnosed else None})
        c = [o["created_after_confirming_ingest_ms"] for o in out if o["created_after_confirming_ingest_ms"] is not None]
        d = [o["diagnosed_after_created_ms"] for o in out if o["diagnosed_after_created_ms"] is not None]
        return {"runs": out, "incident_created_ms_median": statistics.median(c) if c else None,
                "diagnosis_ms_median": statistics.median(d) if d else None}

    # ---------------------------------------------------------------- 3. read queries
    async def read_queries(self, n: int = 50) -> dict:
        servers = (await self.http.get("/api/v1/servers?page_size=5", headers=self.h)).json()["items"]
        sid = servers[0]["id"]
        endpoints = {
            "dashboard_summary_1h": "/api/v1/dashboard/summary?minutes=60",
            "metrics_history_24h": f"/api/v1/metrics/history?server_id={sid}&minutes=1440",
            "metrics_history_1h": f"/api/v1/metrics/history?server_id={sid}&minutes=60",
            "logs_search": "/api/v1/logs/search?q=timeout&page_size=50",
            "incidents_list": "/api/v1/incidents?page_size=50",
            "servers_list": "/api/v1/servers?page_size=50",
        }
        out = {}
        for name, url in endpoints.items():
            lat = []
            for _ in range(n):
                t0 = time.perf_counter()
                r = await self.http.get(url, headers=self.h)
                lat.append((time.perf_counter() - t0) * 1000)
                r.raise_for_status()
            out[name] = {"p50_ms": pct(lat, 0.5), "p95_ms": pct(lat, 0.95)}
        return out

    # ---------------------------------------------------------------- 4. worker throughput
    async def worker_throughput(self, servers: int = 50, batches: int = 4, batch: int = 50) -> dict:
        auths = await asyncio.gather(*(self.register(f"tpbench-{i:03d}") for i in range(servers)))
        ags = [make_agent(f"tpbench-{i:03d}", 300 + i) for i in range(servers)]
        start = datetime.now(timezone.utc) - timedelta(seconds=5 * batches * batch)
        t0 = time.monotonic()
        events = 0
        for b in range(batches):
            payloads = [[ag.next_event(start + timedelta(seconds=5 * (b * batch + j))) for j in range(batch)] for ag in ags]
            await asyncio.gather(*(self.send(a, p) for a, p in zip(auths, payloads, strict=False)))
            events += servers * batch
        ingest_s = time.monotonic() - t0
        tasks = servers * batches
        while True:
            q = (await self.http.get("/api/v1/system/queue", headers=self.h)).json()["stats"]
            if q.get("queued", 0) == 0 and q.get("inflight", 0) == 0:
                break
            if time.monotonic() - t0 > 600:
                break
            await asyncio.sleep(0.5)
        total_s = time.monotonic() - t0
        return {"servers": servers, "events": events, "analysis_tasks": tasks, "transport_retries": Bench.retries,
                "ingest_seconds": round(ingest_s, 2),
                "ingest_events_per_s": round(events / ingest_s, 1), "drain_seconds": round(total_s, 2),
                "events_analysed_per_s": round(events / total_s, 1)}


async def main(args) -> None:
    creds = json.loads(Path(args.creds).read_text())
    b = Bench(args.api, creds)
    await b.login()
    res: dict = {"generated_at": datetime.now(timezone.utc).isoformat(), "api": args.api,
                 "host": {"platform": platform.platform(), "processor": platform.processor()}}
    out = Path("reports/system_benchmarks.json")
    if out.exists():  # keep earlier sections when running a subset with --only
        res = {**json.loads(out.read_text()), **res}
    parts = set(args.only or ["read", "ws", "incident", "throughput"])
    if "read" in parts:
        res["read_queries"] = await b.read_queries()
        print("read queries", json.dumps(res["read_queries"]))
    if "ws" in parts:
        res["websocket"] = [await b.ws_fanout(n, seconds=args.ws_seconds) for n in args.ws_clients]
        print("websocket", json.dumps(res["websocket"]))
    if "incident" in parts:
        res["incident_latency"] = await b.incident_latency()
        print("incident latency", json.dumps(res["incident_latency"]))
    if "throughput" in parts:
        res[f"worker_throughput_{args.label}"] = await b.worker_throughput()
        print("worker throughput", json.dumps(res[f"worker_throughput_{args.label}"]))
    Path("reports").mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=2))
    await b.http.aclose()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--creds", default=".demo-credentials")
    ap.add_argument("--ws-clients", type=int, nargs="+", default=[100, 500])
    ap.add_argument("--ws-seconds", type=int, default=30)
    ap.add_argument("--only", nargs="*", choices=["read", "ws", "incident", "throughput"])
    ap.add_argument("--label", default="default", help="suffix for the throughput result, e.g. shards1 / shards2")
    asyncio.run(main(ap.parse_args()))
