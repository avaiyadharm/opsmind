from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.dependencies import ContainerDep, OperatorDep, SessionDep, UserDep, org_server
from app.core.observability import metrics
from app.schemas.incidents import DiagnosisOut
from app.schemas.knowledge import ChatIn, ChatOut, DiagnoseIn
from app.services import diagnosis_service
from app.services.audit import audit

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/chat", response_model=ChatOut)
async def chat(body: ChatIn, user: UserDep, session: SessionDep, c: ContainerDep):
    if body.server_id:
        await org_server(session, user, body.server_id)
    assistant = diagnosis_service.build_assistant(session, c, user.organization_id)
    try:
        async with asyncio.timeout(42):
            with metrics_timer("assistant_seconds"):
                ans = await assistant.ask(body.message, body.history, body.server_id)
            audit(session, user.organization_id, user.id, "ai.chat", "assistant", None, tools=ans.tools_used, model=ans.model_name)
            await session.commit()
    except TimeoutError:
        raise HTTPException(504, "The assistant timed out. Try again or narrow the question to one server.") from None
    payload = ChatOut(answer=ans.answer, evidence=[{"id": e.id, "kind": e.kind, "title": e.title, "content": e.content[:800]}
                                                   for e in ans.evidence], tools_used=ans.tools_used,
                      model_name=ans.model_name, insufficient_evidence=ans.insufficient_evidence, trace=ans.trace,
                      mode=ans.mode, fallback_reason=ans.fallback_reason)
    if not body.stream:
        return payload

    async def gen():
        # NDJSON stream: metadata first, then answer deltas, then done
        yield json.dumps({"type": "meta", **payload.model_dump(exclude={"answer"})}) + "\n"
        async for delta in assistant.stream(ans):
            yield json.dumps({"type": "delta", "text": delta}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson")


@router.post("/diagnose", response_model=DiagnosisOut)
async def diagnose(body: DiagnoseIn, user: OperatorDep, session: SessionDep, c: ContainerDep):
    return await diagnosis_service.diagnose(session, c, body.incident_id, user.organization_id)


@router.get("/status")
async def status(user: UserDep, c: ContainerDep):
    healthy = await c.provider.health() if c.provider else True
    return {"provider": c.settings.llm_provider, "model": c.provider.label if c.provider else "deterministic-rules",
            "healthy": healthy, "error": "Provider configuration unavailable" if c.provider_error else None,
            "circuit": getattr(getattr(c.provider, "breaker", None), "state", None)}


class metrics_timer:  # noqa: N801  (tiny context manager)
    def __init__(self, name: str) -> None:
        self.name = name

    def __enter__(self):
        import time

        self.t0 = time.perf_counter()

    def __exit__(self, *exc):
        import time

        metrics.observe(self.name, time.perf_counter() - self.t0)
