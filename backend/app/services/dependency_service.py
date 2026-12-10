"""Service dependency graph per organisation (built from declared edges only)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.structures import DependencyGraph
from app.models import ServiceDependency, ServiceNode


async def load_graph(session: AsyncSession, org_id: str) -> tuple[DependencyGraph, dict[str, ServiceNode]]:
    nodes = {n.id: n for n in (await session.execute(select(ServiceNode).where(ServiceNode.organization_id == org_id))).scalars()}
    g = DependencyGraph()
    for n in nodes:
        g.add_node(n)
    for e in (await session.execute(select(ServiceDependency).where(ServiceDependency.organization_id == org_id))).scalars():
        g.add_edge(e.source_id, e.target_id)
    return g, nodes


async def impact_for_server(session: AsyncSession, org_id: str, server_id: str) -> tuple[list[str], list[str], int]:
    """Services hosted on ``server_id`` + everything transitively depending on them (BFS),
    and what they depend on (DFS). Returns (impacted names, upstream names, max importance)."""
    g, nodes = await load_graph(session, org_id)
    hosted = [nid for nid, n in nodes.items() if n.server_id == server_id]
    impacted: dict[str, int] = {}
    upstream: list[str] = []
    for nid in hosted:
        impacted[nid] = 0
        impacted.update({k: v for k, v in g.impacted_by(nid).items() if k not in impacted})
        upstream += [u for u in g.upstream_of(nid) if u not in hosted]
    importance = max([nodes[i].importance for i in impacted] or [1])
    return ([nodes[i].name for i in sorted(impacted, key=lambda k: impacted[k])],
            list(dict.fromkeys(nodes[u].name for u in upstream)), importance)
