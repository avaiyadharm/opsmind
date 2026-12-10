from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.dependencies import ContainerDep, OperatorDep, SessionDep, UserDep
from app.core.errors import AppError
from app.models import AIDiagnosis, Incident, IncidentEvent, IncidentEvidence, Membership, Server
from app.schemas.common import Page
from app.schemas.incidents import (
    AckIn,
    AssignIn,
    DiagnosisOut,
    EvidenceOut,
    IncidentDetailOut,
    IncidentOut,
    ResolveIn,
    StatusIn,
    TimelineOut,
)
from app.services import diagnosis_service, incident_service, knowledge_service
from app.services.audit import audit

router = APIRouter(prefix="/incidents", tags=["incidents"])
SORTS = {"detected_at": Incident.detected_at, "severity": Incident.severity, "status": Incident.status,
         "anomaly_score": Incident.anomaly_score, "last_seen_at": Incident.last_seen_at}


async def _hostnames(session, ids) -> dict[str, str]:
    ids = [i for i in ids if i]
    return dict((await session.execute(select(Server.id, Server.hostname).where(Server.id.in_(ids)))).all()) if ids else {}


@router.get("", response_model=Page[IncidentOut])
async def list_incidents(user: UserDep, session: SessionDep, status: list[str] | None = Query(None),
                         severity: list[str] | None = Query(None), server_id: str | None = None, q: str | None = None,
                         start: datetime | None = None, end: datetime | None = None,
                         sort: str = Query("-detected_at", pattern="^-?(detected_at|severity|status|anomaly_score|last_seen_at)$"),
                         page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    base = select(Incident).where(Incident.organization_id == user.organization_id)
    if status:
        base = base.where(Incident.status.in_(status))
    if severity:
        base = base.where(Incident.severity.in_(severity))
    if server_id:
        base = base.where(Incident.server_id == server_id)
    if q:
        base = base.where(Incident.title.ilike(f"%{q}%"))
    if start:
        base = base.where(Incident.detected_at >= start)
    if end:
        base = base.where(Incident.detected_at <= end)
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    col = SORTS[sort.lstrip("-")]
    rows = (await session.execute(base.order_by(col.desc() if sort.startswith("-") else col)
                                  .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    hosts = await _hostnames(session, {r.server_id for r in rows})
    return Page(items=[IncidentOut.model_validate(r).model_copy(update={"hostname": hosts.get(r.server_id) if r.server_id else None}) for r in rows],
                total=total, page=page, page_size=page_size)


@router.get("/{incident_id}", response_model=IncidentDetailOut)
async def get_incident(incident_id: str, user: UserDep, session: SessionDep):
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    ev = (await session.execute(select(IncidentEvidence).where(IncidentEvidence.incident_id == inc.id))).scalars().all()
    diags = (await session.execute(select(AIDiagnosis).where(AIDiagnosis.incident_id == inc.id)
                                   .order_by(AIDiagnosis.created_at.desc()).limit(5))).scalars().all()
    related = await incident_service.related_incidents(session, inc)
    hosts = await _hostnames(session, {inc.server_id, *(r.server_id for r in related)})
    return IncidentDetailOut.model_validate(inc).model_copy(update={
        "hostname": hosts.get(inc.server_id) if inc.server_id else None, "evidence": [EvidenceOut.model_validate(e) for e in ev],
        "diagnoses": [DiagnosisOut.model_validate(d) for d in diags],
        "related": [IncidentOut.model_validate(r).model_copy(update={"hostname": hosts.get(r.server_id) if r.server_id else None}) for r in related]})


@router.get("/{incident_id}/timeline", response_model=list[TimelineOut])
async def timeline(incident_id: str, user: UserDep, session: SessionDep):
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    rows = (await session.execute(select(IncidentEvent).where(IncidentEvent.incident_id == inc.id)
                                  .order_by(IncidentEvent.timestamp))).scalars().all()
    return [TimelineOut.model_validate(r) for r in rows]


@router.post("/{incident_id}/acknowledge", response_model=IncidentOut)
async def acknowledge(incident_id: str, user: OperatorDep, session: SessionDep, body: AckIn | None = None):
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    audit(session, user.organization_id, user.id, "incident.acknowledge", "incident", inc.id)
    return await incident_service.transition(session, inc, "acknowledged", user.id, body.note if body else None)


@router.post("/{incident_id}/status", response_model=IncidentOut)
async def set_status(incident_id: str, body: StatusIn, user: OperatorDep, session: SessionDep):
    if body.status == "resolved":
        raise AppError("use /resolve with resolution notes")
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    audit(session, user.organization_id, user.id, f"incident.{body.status}", "incident", inc.id)
    return await incident_service.transition(session, inc, body.status, user.id, body.note)


@router.post("/{incident_id}/assign", response_model=IncidentOut)
async def assign(incident_id: str, body: AssignIn, user: OperatorDep, session: SessionDep):
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    if body.user_id:
        member = (await session.execute(select(Membership).where(Membership.user_id == body.user_id,
                                                                 Membership.organization_id == user.organization_id))).scalar_one_or_none()
        if member is None or member.role == "viewer":
            raise AppError("assignee must be an operator or admin of this organization")
    inc.assigned_user_id = body.user_id
    await incident_service.add_event(session, inc.id, "assigned", f"assigned to {body.user_id or 'nobody'}", user.id)
    audit(session, user.organization_id, user.id, "incident.assign", "incident", inc.id, assignee=body.user_id)
    await session.commit()
    return inc


@router.post("/{incident_id}/resolve", response_model=IncidentOut)
async def resolve(incident_id: str, body: ResolveIn, user: OperatorDep, session: SessionDep, c: ContainerDep):
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    inc.resolution_notes = body.resolution_notes
    audit(session, user.organization_id, user.id, "incident.resolve", "incident", inc.id)
    inc = await incident_service.transition(session, inc, "resolved", user.id, "resolved")
    if body.add_to_knowledge_base:
        server = await session.get(Server, inc.server_id) if inc.server_id else None
        diag = (await session.execute(select(AIDiagnosis.summary).where(AIDiagnosis.incident_id == inc.id)
                                      .order_by(AIDiagnosis.created_at.desc()).limit(1))).scalar_one_or_none()
        doc = await knowledge_service.incident_to_document(session, c, inc, server.hostname if server else "unknown", diag)
        if doc:
            await incident_service.add_event(session, inc.id, "knowledge", f"Added to knowledge base as document {doc.id}")
            await session.commit()
    return inc


@router.post("/{incident_id}/diagnose", response_model=DiagnosisOut)
async def diagnose(incident_id: str, user: OperatorDep, session: SessionDep, c: ContainerDep):
    """Synchronous (re-)diagnosis on demand; automatic diagnoses run in the AI worker."""
    inc = await incident_service.get_scoped(session, user.organization_id, incident_id)
    audit(session, user.organization_id, user.id, "incident.diagnose", "incident", inc.id)
    return await diagnosis_service.diagnose(session, c, inc.id, user.organization_id)
