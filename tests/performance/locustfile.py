"""Bounded local load test for telemetry ingestion + read APIs.

    locust -f tests/performance/locustfile.py --host http://localhost:8000 \
           --users 100 --spawn-rate 20 --run-time 2m --headless

Each simulated user = one monitoring agent sending a batch every ~5 s, plus a few
dashboard readers. Requires an enrollment key (.demo-credentials from scripts/seed.py).
"""

import json
import os
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path

from locust import HttpUser, between, task

KEY = json.loads(Path(os.environ.get("LOCUST_CREDS", Path(__file__).resolve().parents[2] / ".demo-credentials")).read_text())["enrollment_key"]


class Agent(HttpUser):
    wait_time = between(4.5, 5.5)

    def on_start(self):
        r = self.client.post("/api/v1/agents/register", json={
            "enrollment_key": KEY, "hostname": f"load-{uuid.uuid4().hex[:6]}", "machine_id": f"load-{uuid.uuid4().hex}",
            "simulated": True, "operating_system": "Linux (load test)"})
        d = r.json()
        self.h = {"Authorization": f"Agent {d['agent_id']}:{d['token']}"}

    @task
    def send(self):
        ev = {"event_id": uuid.uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
              "cpu_usage": random.uniform(10, 40), "memory_usage": random.uniform(40, 60), "disk_usage": 55.0,
              "network_sent_rate": 1e5, "network_recv_rate": 2e5, "load_avg_1": 1.2, "process_count": 300}
        self.client.post("/api/v1/metrics/batch", json={"events": [ev]}, headers=self.h, name="/metrics/batch")
