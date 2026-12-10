from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.dependencies import AdminDep, AgentDep, SessionDep, UserDep, utcnow
from app.core.config import get_settings
from app.core.errors import NotFound, Unauthorized
from app.core.security import hash_token, new_opaque_token, tokens_equal
from app.models import Agent, Organization, Server
from app.schemas.telemetry import AgentOut, AgentRegisterIn, AgentRegisterOut, HeartbeatIn
from app.services.audit import audit
from app.services.events import Event, bus

router = APIRouter(prefix="/agents", tags=["agents"])


async def _org_for_enrollment(session, key: str) -> Organization:
    """Enrollment keys: per-org key stored hashed in org.settings, or the global dev key
    (maps to the first organisation). Compared in constant time."""
    h = hash_token(key)
    for org in (await session.execute(select(Organization))).scalars():
        if tokens_equal(org.settings.get("enrollment_key_hash", ""), h):
            return org
    s = get_settings()
    if s.agent_enrollment_key and tokens_equal(hash_token(s.agent_enrollment_key), h):
        org = (await session.execute(select(Organization).order_by(Organization.created_at))).scalars().first()
        if org:
            return org
    raise Unauthorized("invalid enrollment key")


@router.post("/register", response_model=AgentRegisterOut, status_code=201)
async def register(body: AgentRegisterIn, session: SessionDep):
    org = await _org_for_enrollment(session, body.enrollment_key)
    server = (await session.execute(select(Server).where(Server.organization_id == org.id,
                                                         Server.machine_id == body.machine_id))).scalar_one_or_none()
    if server is None:
        server = Server(organization_id=org.id, machine_id=body.machine_id, hostname=body.hostname,
                        is_simulated=body.simulated)
        session.add(server)
    server.hostname, server.operating_system = body.hostname, body.operating_system
    server.kernel_version, server.architecture = body.kernel_version, body.architecture
    server.last_seen, server.status = utcnow(), "online"
    await session.flush()
    # re-registration revokes previous agent credentials for this machine
    for old in (await session.execute(select(Agent).where(Agent.server_id == server.id, Agent.status == "active"))).scalars():
        old.status = "revoked"
    token = new_opaque_token()
    agent = Agent(server_id=server.id, token_hash=hash_token(token), version=body.agent_version)
    session.add(agent)
    await session.flush()
    audit(session, org.id, None, "agent.register", "agent", agent.id, hostname=body.hostname, simulated=body.simulated)
    await session.commit()
    await bus.publish(Event("server.status", org.id, {"server_id": server.id, "status": "online", "hostname": server.hostname}, server.id))
    return AgentRegisterOut(agent_id=agent.id, token=token, server_id=server.id)


@router.post("/heartbeat")
async def heartbeat(body: HeartbeatIn, principal: AgentDep, session: SessionDep):
    a, s = principal.agent, principal.server
    a.last_heartbeat = utcnow()
    info = body.model_dump()
    a.heartbeat_info = {k: info.get(k) for k in ("buffered", "dropped", "stats", "uptime_seconds", "agent_version") if k in info}
    s.last_seen = a.last_heartbeat
    await session.commit()
    await bus.publish(Event("agent.heartbeat", s.organization_id, {
        "server_id": s.id, "agent_id": a.id, "hostname": s.hostname, "at": a.last_heartbeat.isoformat(),
        "buffered": a.heartbeat_info.get("buffered"), "dropped": a.heartbeat_info.get("dropped")}, s.id))
    return {"status": "ok", "server_id": s.id}


@router.get("", response_model=list[AgentOut])
async def list_agents(user: UserDep, session: SessionDep):
    rows = (await session.execute(select(Agent, Server.hostname).join(Server).where(Server.organization_id == user.organization_id)
                                  .order_by(Agent.created_at.desc()))).all()
    return [AgentOut.model_validate(a).model_copy(update={"hostname": h}) for a, h in rows]


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: str, user: UserDep, session: SessionDep):
    row = (await session.execute(select(Agent, Server.hostname).join(Server).where(
        Agent.id == agent_id, Server.organization_id == user.organization_id))).first()
    if row is None:
        raise NotFound("agent not found")
    return AgentOut.model_validate(row[0]).model_copy(update={"hostname": row[1]})


@router.post("/{agent_id}/revoke")
async def revoke(agent_id: str, user: AdminDep, session: SessionDep):
    row = (await session.execute(select(Agent).join(Server).where(Agent.id == agent_id,
                                                                  Server.organization_id == user.organization_id))).scalar_one_or_none()
    if row is None:
        raise NotFound("agent not found")
    row.status = "revoked"
    audit(session, user.organization_id, user.id, "agent.revoke", "agent", agent_id)
    await session.commit()
    return {"status": "revoked"}


@router.post("/enrollment-key")
async def rotate_enrollment_key(user: AdminDep, session: SessionDep):
    """Generate a new per-organisation enrollment key (shown once, stored hashed)."""
    org = await session.get(Organization, user.organization_id)
    if org is None:
        raise NotFound("organization not found")
    key = "enr_" + new_opaque_token(24)
    org.settings = {**org.settings, "enrollment_key_hash": hash_token(key)}
    audit(session, org.id, user.id, "agent.enrollment_key_rotated", "organization", org.id)
    await session.commit()
    return {"enrollment_key": key, "note": "Shown once. Configure agents with OPSMIND_AGENT_ENROLLMENT_KEY."}
