"""End-to-end verification of ML training + RAG evaluation + simulated scenario -> incident -> KB."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np

from backend.tests.helpers import auth, drain, register_agent, register_and_login
from ml_engine.synthetic import GeneratorConfig, TelemetryGenerator, default_profiles
from ml_engine.training.train import run as train_models
from rag_engine.evaluation.evaluate import run as eval_rag
from scripts.simulate import VirtualAgent


async def test_end_to_end_ml_training_simulation_rag_and_resolution(app_ctx, tmp_path):
    app, client = app_ctx

    # 1. Train ML models into the app's model_dir and verify reports are generated
    model_dir = app.state.container.settings.model_dir
    report_dir = tmp_path / "reports"
    ml_rep = train_models(
        SimpleNamespace(data=None, steps=1200, servers=2, seed=7, model_dir=model_dir, report_dir=str(report_dir))
    )
    assert (report_dir / "ml_evaluation.json").exists()
    assert ml_rep["models"]["isolation_forest"]["event_recall"] >= 0.5
    app.state.container.reload_detector()

    # 2. Evaluate RAG retrieval on the bundled knowledge base (offline hashing embedder)
    rag_rep = eval_rag(kb="knowledge_base", embedding="hashing", rerank=False, k=5, report_dir=str(report_dir))
    assert rag_rep["results"]["hybrid"]["recall"] >= 0.8

    # 3. Register admin, index a runbook, and stream VirtualAgent simulated telemetry
    h = auth(await register_and_login(client))
    rb = b"# Runbook: Network Retry Storm\n## Symptoms\nETIMEDOUT calling payments-api.\n## Fix\nEnable circuit breaker.\n"
    assert (
        await client.post(
            "/api/v1/knowledge/documents",
            headers=h,
            files={"file": ("retry-storm.md", rb, "text/markdown")},
            data={"document_type": "runbook"},
        )
    ).status_code == 201
    await drain(app)

    _, agent_h = await register_agent(client, machine_id="sim-web-01", hostname="web-01")
    prof = default_profiles(1)[0]
    base_df = TelemetryGenerator(GeneratorConfig(seed=42)).normal(prof, 400)
    base = {
        k: base_df[k].to_numpy()
        for k in ("cpu_usage", "memory_usage", "disk_usage", "network_sent_rate", "network_recv_rate", "load_avg_1", "process_count")
    }
    va = VirtualAgent(prof, base)

    t0 = datetime.now(UTC) - timedelta(minutes=10)
    normal = [va.next_event(t0 + timedelta(seconds=5 * i)) for i in range(60)]
    va.start("cpu_spike", 8)
    spike = [va.next_event(t0 + timedelta(seconds=5 * (60 + i))) for i in range(8)]
    for ev in spike:
        assert np.isfinite(ev["cpu_usage"])
    for chunk in (normal[:30], normal[30:], spike):
        r = await client.post("/api/v1/metrics/batch", json={"events": chunk}, headers=agent_h)
        assert r.status_code == 200
        await drain(app)

    # 4. Incident created + diagnosed + assistant queries real telemetry
    incs = (await client.get("/api/v1/incidents", headers=h)).json()
    assert incs["total"] >= 1
    inc_id = incs["items"][0]["id"]
    detail = (await client.get(f"/api/v1/incidents/{inc_id}", headers=h)).json()
    assert detail["diagnoses"] and detail["diagnoses"][0]["report"]["requires_human_review"] is True

    chat = (await client.post("/api/v1/ai/chat", headers=h, json={"message": "What happened during the last incident?"})).json()
    assert "recent_incidents" in chat["tools_used"] and not chat["insufficient_evidence"]
