from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies import AdminDep, SessionDep, UserDep
from app.core.errors import AppError, NotFound
from app.core.structures import CycleError
from app.models import Incident, Server, ServiceDependency, ServiceNode
from app.services.audit import audit
from app.services.dependency_service import load_graph

router = APIRouter(prefix="/services", tags=["services"])


@router.get("/dependencies")
async def dependencies(user: UserDep, session: SessionDep):
    """Declared dependency graph + incident overlay. Only declared edges are returned
    (no inferred dependencies)."""
    g, nodes = await load_graph(session, user.organization_id)
    servers = {s.id: s for s in (await session.execute(select(Server).where(Server.organization_id == user.organization_id))).scalars()}
    active: dict[str, list[dict[str, Any]]] = {}
    for i in (await session.execute(select(Incident).where(Incident.organization_id == user.organization_id,
                                                           Incident.status != "resolved"))).scalars():
        if i.server_id:
            active.setdefault(i.server_id, []).append({"id": i.id, "severity": i.severity, "title": i.title})
    affected_nodes: set[str] = set()
    for nid, n in nodes.items():
        if n.server_id in active:
            affected_nodes.add(nid)
            affected_nodes.update(g.impacted_by(nid))
    cycle = g.find_cycle()
    try:
        order = g.topological_order()
    except CycleError:
        order = []
    return {
        "nodes": [{"id": nid, "name": n.name, "kind": n.kind, "importance": n.importance, "server_id": n.server_id,
                   "hostname": servers[n.server_id].hostname if n.server_id in servers else None,
                   "server_status": servers[n.server_id].status if n.server_id in servers else None,
                   "incidents": active.get(n.server_id, []) if n.server_id else [], "directly_affected": n.server_id in active,
                   "impacted": nid in affected_nodes and n.server_id not in active,
                   "depends_on": sorted(nodes[t].name for t in g.out[nid]),
                   "dependants": sorted(nodes[s].name for s in g.inc[nid])} for nid, n in nodes.items()],
        "edges": [{"source": a, "target": b} for a, bs in g.out.items() for b in bs],
        "cycle": [nodes[c].name for c in cycle] if cycle else None,
        "startup_order": [nodes[n].name for n in order],
    }


class NodeIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field("service", pattern="^(service|database|cache|queue|server|external|load_balancer)$")
    server_id: str | None = None
    importance: int = Field(1, ge=1, le=3)


class EdgeIn(BaseModel):
    source_id: str
    target_id: str


@router.post("/nodes", status_code=201)
async def add_node(body: NodeIn, user: AdminDep, session: SessionDep):
    if body.server_id and not (await session.execute(select(Server.id).where(
            Server.id == body.server_id, Server.organization_id == user.organization_id))).first():
        raise NotFound("server not found")
    n = ServiceNode(organization_id=user.organization_id, **body.model_dump())
    session.add(n)
    audit(session, user.organization_id, user.id, "service.create", "service", None, name=body.name)
    await session.commit()
    return {"id": n.id}


@router.post("/edges", status_code=201)
async def add_edge(body: EdgeIn, user: AdminDep, session: SessionDep):
    if body.source_id == body.target_id:
        raise AppError("a service cannot depend on itself")
    g, nodes = await load_graph(session, user.organization_id)
    if body.source_id not in nodes or body.target_id not in nodes:
        raise NotFound("service not found")
    g.add_edge(body.source_id, body.target_id)
    cycle = g.find_cycle()
    if cycle:  # reject edges that would create a cycle (keeps topological analysis valid)
        raise AppError("edge would create a dependency cycle", {"cycle": [nodes[c].name for c in cycle]})
    session.add(ServiceDependency(organization_id=user.organization_id, **body.model_dump()))
    await session.commit()
    return {"status": "created"}


@router.delete("/nodes/{node_id}", status_code=204)
async def delete_node(node_id: str, user: AdminDep, session: SessionDep):
    n = (await session.execute(select(ServiceNode).where(ServiceNode.id == node_id,
                                                         ServiceNode.organization_id == user.organization_id))).scalar_one_or_none()
    if n is None:
        raise NotFound("service not found")
    await session.delete(n)
    await session.commit()
