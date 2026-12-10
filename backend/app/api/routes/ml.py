from __future__ import annotations

import asyncio
import json
from datetime import UTC
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies import AdminDep, ContainerDep, SessionDep, UserDep, org_server
from app.core.errors import AppError, NotFound
from app.models import Metric
from app.services.audit import audit
from ml_engine.registry import ModelRegistry

router = APIRouter(prefix="/ml", tags=["ml"])
_training_lock = asyncio.Lock()
_training_state: dict = {"status": "idle"}


@router.get("/models")
async def models(user: UserDep, c: ContainerDep):
    reg = ModelRegistry(c.settings.model_dir)
    entries = reg.list()
    return {"online_detector": c.detector.model_label, "configured_algorithm": c.settings.active_detector,
            "trained": bool(entries), "training": _training_state,
            "models": [{**e.__dict__, "artifact_location": e.artifact_location} for e in sorted(entries, key=lambda e: e.created_at, reverse=True)]}


class TrainIn(BaseModel):
    steps: int = Field(8000, ge=1000, le=50_000)
    servers: int = Field(4, ge=1, le=12)
    seed: int = 42


@router.post("/train", status_code=202)
async def train(body: TrainIn, user: AdminDep, session: SessionDep, c: ContainerDep):
    """Retrain on reproducible synthetic data in a worker thread (CPU-bound). Real labelled
    datasets can be trained offline with ``python -m ml_engine.training.train --data``."""
    if _training_lock.locked():
        raise AppError("training already running")
    audit(session, user.organization_id, user.id, "ml.train", "model", None, **body.model_dump())
    await session.commit()

    async def job():
        async with _training_lock:
            from ml_engine.training.train import run

            _training_state.update(status="running", params=body.model_dump())
            try:
                args = SimpleNamespace(data=None, steps=body.steps, servers=body.servers, seed=body.seed,
                                       model_dir=c.settings.model_dir, report_dir="reports")
                report = await asyncio.to_thread(run, args)
                c.reload_detector()
                _training_state.update(status="completed", best=report["best_by_test_f1"])
            except Exception as exc:
                _training_state.update(status="failed", error=str(exc)[:500])

    asyncio.create_task(job())
    return {"status": "started"}


class ActivateIn(BaseModel):
    model_name: str
    model_version: str


@router.post("/models/activate")
async def activate(body: ActivateIn, user: AdminDep, session: SessionDep, c: ContainerDep):
    """Activate a version (also used for rollback). Takes effect for the online detector
    when the algorithm matches OPSMIND_ACTIVE_DETECTOR."""
    try:
        ModelRegistry(c.settings.model_dir).activate(body.model_name, body.model_version)
    except KeyError as exc:
        raise NotFound(str(exc)) from exc
    audit(session, user.organization_id, user.id, "ml.activate", "model", f"{body.model_name}:{body.model_version}")
    await session.commit()
    return {"online_detector": c.reload_detector()}


@router.get("/evaluation")
async def evaluation(user: UserDep):
    out = {}
    for name in ("ml_evaluation", "forecast_evaluation", "rag_evaluation_minilm", "rag_evaluation_hashing"):
        p = Path("reports") / f"{name}.json"
        out[name] = json.loads(p.read_text()) if p.exists() else None
    return out


@router.get("/forecasts")
async def forecasts(server_id: str, user: UserDep, session: SessionDep, horizon: int = 12, metric: str = "cpu_usage"):
    """Short-horizon forecast. The LSTM did not beat simple baselines in our evaluation
    (reports/forecast_evaluation.json), so production uses a damped-trend baseline:
    last value + damped linear trend fitted on the last 5 minutes. Clearly labelled."""
    import numpy as np

    if metric not in ("cpu_usage", "memory_usage", "disk_usage"):
        raise AppError("metric must be cpu_usage, memory_usage or disk_usage")
    await org_server(session, user, server_id)
    rows = (await session.execute(select(Metric.timestamp, getattr(Metric, metric)).where(Metric.server_id == server_id)
                                  .order_by(Metric.timestamp.desc()).limit(60))).all()
    pts = [(t, v) for t, v in reversed(rows) if v is not None]
    if len(pts) < 12:
        return {"method": None, "points": [], "note": "not enough data (need ≥ 12 samples)"}
    y = np.array([v for _, v in pts], dtype=float)
    step = float(np.median(np.diff([t.timestamp() for t, _ in pts]))) or 5.0
    slope = float(np.polyfit(np.arange(len(y)), y, 1)[0])
    last_t = pts[-1][0].timestamp()
    out, val, phi = [], float(y[-1]), 0.9
    for h in range(1, horizon + 1):
        val = val + slope * phi ** h
        out.append({"t": last_t + h * step, "value": round(float(np.clip(val, 0, 100)), 2)})
    from datetime import datetime

    for p in out:
        p["t"] = datetime.fromtimestamp(p["t"], tz=UTC).isoformat()
    return {"method": "damped_trend_baseline", "metric": metric, "horizon_steps": horizon, "step_seconds": step,
            "points": out, "note": "Forecast (not an observation). LSTM retained for research only; see evaluation."}
