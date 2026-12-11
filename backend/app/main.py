"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import admin, agents, ai, auth, dashboard, health, incidents, knowledge, logs, metrics, ml, servers, services
from app.core import tracing
from app.core.config import Settings, get_settings
from app.core.container import Container, build_container
from app.core.errors import AppError
from app.core.logging import configure_logging, request_id_var
from app.database.session import dispose_engine
from app.middleware.http import HttpMiddleware, RateLimiter
from app.services.events import Event, bus
from app.websocket import routes as ws_routes

log = logging.getLogger("opsmind")

CHANNEL_OF = {"metrics.ingested": "metrics", "server.status": "servers", "agent.heartbeat": "servers", "incident.created": "incidents",
              "incident.updated": "incidents", "incident.diagnosed": "incidents", "log.ingested": "logs",
              "anomaly.detected": "anomalies"}


def wire_events(c: Container) -> None:
    """Observer wiring: bus events -> WebSocket channels (+ Redis fan-out across processes)."""

    async def to_ws(ev: Event) -> None:
        ch = CHANNEL_OF.get(ev.type)
        if ch:
            c.ws.broadcast(ev.organization_id, ch, {"type": ev.type, "ts": ev.ts, "data": ev.data}, ev.server_id)

    bus.clear()  # one composition root per process (tests build several apps)
    if c.redis is not None:
        # Several API processes/replicas: a browser is connected to only one of them, so every
        # event must reach every process. Publish to Redis; each process (including this one)
        # delivers what it receives from the subscription. Local delivery as well would
        # duplicate messages on the originating process.
        from app.websocket.redis_bridge import publish_to_redis

        bus.subscribe("*", publish_to_redis(c.redis))
    else:
        for t in CHANNEL_OF:
            bus.subscribe(t, to_ws)


def create_app(settings: Settings | None = None, container: Container | None = None, start_workers: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = app.state.container
        if settings.is_sqlite:
            from app.database.migrate import upgrade_to_head

            await asyncio.to_thread(upgrade_to_head)
        c.tracer_provider = tracing.configure(settings.otlp_traces_endpoint, "opsmind-api", settings.trace_sample_ratio)
        run_workers = settings.run_workers_inprocess if start_workers is None else start_workers
        if run_workers:
            from app.workers.runner import WorkerPool

            pool = WorkerPool(c, settings.worker_concurrency)
            c.background += pool.start()
            app.state.pool = pool
        if c.redis is not None:
            from app.websocket.redis_bridge import subscribe_from_redis

            async def deliver(ev):
                ch = CHANNEL_OF.get(ev.type)
                if ch:
                    c.ws.broadcast(ev.organization_id, ch, {"type": ev.type, "ts": ev.ts, "data": ev.data}, ev.server_id)

            c.background.append(asyncio.create_task(subscribe_from_redis(c.redis, deliver)))
        log.info("OpsMind API started (env=%s, db=%s, redis=%s, llm=%s)", settings.env,
                 "sqlite" if settings.is_sqlite else "postgresql", bool(settings.redis_url), settings.llm_provider)
        yield
        if getattr(app.state, "pool", None):
            app.state.pool.stop.set()
        for t in c.background:
            t.cancel()
        await asyncio.gather(*c.background, return_exceptions=True)
        await c.queue.close()
        if c.tracer_provider:
            await asyncio.to_thread(c.tracer_provider.shutdown)
        await dispose_engine()

    app = FastAPI(title="OpsMind API", version="0.1.0", lifespan=lifespan,
                  description="AI-powered infrastructure monitoring, anomaly detection and root-cause analysis.")
    c = container or build_container(settings)
    app.state.container = c
    wire_events(c)
    from app.services.notifications import wire_notifications

    c.notifier = wire_notifications(bus, settings.notify_webhook_url, settings.notify_min_severity, settings.notify_webhook_secret)

    app.add_middleware(HttpMiddleware, max_body=settings.max_request_bytes,
                       limiter=RateLimiter(settings.rate_limit_per_minute, c.redis), upload_max=settings.max_upload_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Request-ID"])

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message, "details": exc.details,
                                       "request_id": request_id_var.get()}}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errs = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse({"error": {"code": "validation_error", "message": "invalid request", "details": errs,
                                       "request_id": request_id_var.get()}}, status_code=422)

    api = settings.api_prefix
    for r in (auth, agents, servers, metrics, logs, incidents, knowledge, ai, ml, dashboard, services, admin):
        app.include_router(r.router, prefix=api)
    app.include_router(health.router)
    app.include_router(ws_routes.router)
    return app



