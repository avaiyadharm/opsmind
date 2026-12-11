"""Alert rules, users, settings, audit log, queue status (RBAC-protected)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, exists, func, or_, select, update

from app.api.dependencies import AdminDep, ContainerDep, SessionDep, UserDep
from app.core.errors import Conflict, NotFound
from app.core.security import hash_password
from app.models import (
    AIOutbox,
    AlertRule,
    AnalysisOutbox,
    AuditLog,
    Incident,
    KnowledgeDocument,
    Membership,
    Organization,
    Server,
    User,
)
from app.schemas.auth import InviteIn
from app.schemas.incidents import AlertRuleIn, AlertRuleOut
from app.services.audit import audit

router = APIRouter(tags=["admin"])


@router.get("/alert-rules", response_model=list[AlertRuleOut])
async def list_rules(user: UserDep, session: SessionDep):
    return (await session.execute(select(AlertRule).where(AlertRule.organization_id == user.organization_id)
                                  .order_by(AlertRule.created_at))).scalars().all()


@router.post("/alert-rules", response_model=AlertRuleOut, status_code=201)
async def create_rule(body: AlertRuleIn, user: AdminDep, session: SessionDep):
    r = AlertRule(organization_id=user.organization_id, **body.model_dump())
    session.add(r)
    audit(session, user.organization_id, user.id, "alert_rule.create", "alert_rule", None, **body.model_dump())
    await session.commit()
    return r


async def _rule(session, user, rule_id) -> AlertRule:
    r = (await session.execute(select(AlertRule).where(AlertRule.id == rule_id,
                                                       AlertRule.organization_id == user.organization_id))).scalar_one_or_none()
    if r is None:
        raise NotFound("rule not found")
    return r


@router.put("/alert-rules/{rule_id}", response_model=AlertRuleOut)
async def update_rule(rule_id: str, body: AlertRuleIn, user: AdminDep, session: SessionDep):
    r = await _rule(session, user, rule_id)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit(session, user.organization_id, user.id, "alert_rule.update", "alert_rule", r.id)
    await session.commit()
    return r


@router.delete("/alert-rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: str, user: AdminDep, session: SessionDep):
    r = await _rule(session, user, rule_id)
    await session.delete(r)
    audit(session, user.organization_id, user.id, "alert_rule.delete", "alert_rule", rule_id)
    await session.commit()


@router.get("/users")
async def users(user: UserDep, session: SessionDep):
    rows = (await session.execute(select(User, Membership.role).join(Membership).where(
        Membership.organization_id == user.organization_id).order_by(User.created_at))).all()
    return [{"id": u.id, "name": u.name, "email": u.email, "role": r, "is_active": u.is_active, "created_at": u.created_at}
            for u, r in rows]


@router.post("/users", status_code=201)
async def add_user(body: InviteIn, user: AdminDep, session: SessionDep):
    if (await session.execute(select(User.id).where(User.email == body.email))).first():
        raise Conflict("email already registered")
    u = User(name=body.name, email=body.email, password_hash=hash_password(body.password), role=body.role)
    session.add(u)
    await session.flush()
    session.add(Membership(organization_id=user.organization_id, user_id=u.id, role=body.role))
    audit(session, user.organization_id, user.id, "user.create", "user", u.id, role=body.role)
    await session.commit()
    return {"id": u.id}


class RoleIn(BaseModel):
    role: str = Field(pattern="^(admin|operator|viewer)$")


@router.put("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, user: AdminDep, session: SessionDep):
    m = (await session.execute(select(Membership).where(Membership.user_id == user_id,
                                                        Membership.organization_id == user.organization_id))).scalar_one_or_none()
    if m is None:
        raise NotFound("user not found")
    if user_id == user.id and body.role != "admin":
        admins = (await session.execute(select(func.count()).select_from(Membership).where(
            Membership.organization_id == user.organization_id, Membership.role == "admin"))).scalar_one()
        if admins <= 1:
            raise Conflict("cannot demote the last admin")
    m.role = body.role
    audit(session, user.organization_id, user.id, "user.role", "user", user_id, role=body.role)
    await session.commit()
    return {"status": "ok"}


@router.get("/settings")
async def get_settings_(user: UserDep, session: SessionDep, c: ContainerDep):
    """Non-secret effective configuration. Secrets (keys, passwords, DSNs) are never returned."""
    s = c.settings
    org = await session.get(Organization, user.organization_id)
    if org is None:
        raise NotFound("organization not found")
    return {
        "organization": {"id": org.id, "name": org.name, "has_enrollment_key": "enrollment_key_hash" in org.settings},
        "monitoring": {"heartbeat_timeout_seconds": s.heartbeat_timeout_seconds, "incident_group_window_seconds": s.incident_group_window_seconds,
                       "incident_cooldown_seconds": s.incident_cooldown_seconds, "anomaly_min_consecutive": s.anomaly_min_consecutive},
        "retention": {"metrics_days": s.metrics_retention_days, "logs_days": s.logs_retention_days},
        "notifications": {"webhook_configured": bool(s.notify_webhook_url), "min_severity": s.notify_min_severity,
                          "signed": bool(s.notify_webhook_secret)},
        "ml": {"active_detector": s.active_detector, "online_model": c.detector.model_label},
        "ai": {"provider": s.llm_provider, "model": s.llm_model if s.llm_provider != "deterministic" else None,
               "api_key_configured": bool(s.llm_api_key), "embedding_backend": s.embedding_backend,
               "embedding_model": s.embedding_model, "reranker_enabled": s.enable_reranker},
        "infrastructure": {"database": "postgresql" if not s.is_sqlite else "sqlite (dev)", "redis": bool(s.redis_url),
                           "qdrant": "server" if s.qdrant_url else "embedded"},
        "note": "Runtime configuration is set through environment variables (see .env.example).",
    }


@router.get("/audit-logs")
async def audit_logs(user: AdminDep, session: SessionDep, page: int = Query(1, ge=1), page_size: int = Query(50, le=200)):
    rows = (await session.execute(select(AuditLog).where(AuditLog.organization_id == user.organization_id)
                                  .order_by(AuditLog.timestamp.desc()).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return [{"id": a.id, "user_id": a.user_id, "action": a.action, "resource_type": a.resource_type,
             "resource_id": a.resource_id, "timestamp": a.timestamp, "metadata": a.meta} for a in rows]


def _ai_scope(org_id: str):
    return or_(
        and_(AIOutbox.kind == "index_document", exists().where(
            KnowledgeDocument.id == AIOutbox.resource_id, KnowledgeDocument.organization_id == org_id)),
        and_(AIOutbox.kind == "diagnose_incident", exists().where(
            Incident.id == AIOutbox.resource_id, Incident.organization_id == org_id)),
    )


@router.post("/system/queue/ai/{job_id}/replay", status_code=202)
async def replay_ai_job(job_id: str, user: AdminDep, session: SessionDep):
    now = datetime.now(UTC)
    statement = update(AIOutbox).where(
        AIOutbox.id == job_id, _ai_scope(user.organization_id),
        AIOutbox.failed_at.is_not(None), AIOutbox.completed_at.is_(None),
    ).values(completed_at=now).returning(AIOutbox.kind, AIOutbox.resource_id, AIOutbox.priority)
    original = (await session.execute(statement)).one_or_none()
    if original is None:
        raise NotFound("replayable AI job not found")
    # A new identity fences delayed deliveries of the original failed job.
    replacement = AIOutbox(kind=original.kind, resource_id=original.resource_id, priority=original.priority)
    session.add(replacement)
    if original.kind == "index_document":
        await session.execute(update(KnowledgeDocument).where(
            KnowledgeDocument.id == original.resource_id,
            KnowledgeDocument.organization_id == user.organization_id,
            KnowledgeDocument.processing_status == "failed",
        ).values(processing_status="pending", error=None))
    await session.flush()
    audit(session, user.organization_id, user.id, "queue.ai.replay", "ai_outbox", job_id,
          replacement_id=replacement.id)
    await session.commit()
    return {"id": replacement.id, "status": "pending"}


@router.get("/system/queue")
async def queue_status(user: AdminDep, session: SessionDep):
    scoped = select(AnalysisOutbox).join(Server, Server.id == AnalysisOutbox.server_id).where(
        Server.organization_id == user.organization_id)
    outstanding = (await session.execute(
        scoped.with_only_columns(func.count(), func.min(AnalysisOutbox.created_at))
        .where(AnalysisOutbox.completed_at.is_(None), AnalysisOutbox.failed_at.is_(None))
    )).one()
    failed = scoped.where(AnalysisOutbox.failed_at.is_not(None))
    dead_count = await session.scalar(failed.with_only_columns(func.count()))
    dead = (await session.scalars(failed.order_by(AnalysisOutbox.failed_at.desc()).limit(20))).all()
    age = max(0, int((datetime.now(UTC) - outstanding[1]).total_seconds())) if outstanding[1] else 0
    ai_jobs = select(AIOutbox).where(_ai_scope(user.organization_id))
    ai_pending = await session.scalar(ai_jobs.with_only_columns(func.count()).where(
        AIOutbox.completed_at.is_(None), AIOutbox.failed_at.is_(None)))
    ai_failed = ai_jobs.where(AIOutbox.failed_at.is_not(None), AIOutbox.completed_at.is_(None))
    ai_dead_count = await session.scalar(ai_failed.with_only_columns(func.count()))
    ai_dead = (await session.scalars(ai_failed.order_by(AIOutbox.failed_at.desc()).limit(20))).all()
    return {"stats": {"outstanding": outstanding[0], "oldest_age_seconds": age, "dead": dead_count,
                      "ai_outstanding": ai_pending, "ai_dead": ai_dead_count},
            "dead_letters": [{"kind": "analyze_metrics", "key": f"analysis-outbox:{item.id}",
                              "attempts": item.attempts, "error": item.last_error} for item in dead]
                            + [{"kind": item.kind, "key": f"ai-outbox:{item.id}", "attempts": item.attempts,
                                "error": "AI job failed", "replay_id": item.id} for item in ai_dead]}
