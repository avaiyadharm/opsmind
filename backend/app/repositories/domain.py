"""Organization-scoped repositories for servers and incidents."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.models import Incident, Server
from app.repositories.base import BaseRepository


class ServerRepository(BaseRepository[Server]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Server)

    async def get_for_org(self, organization_id: str, server_id: str) -> Server:
        row = (
            await self.session.execute(
                select(Server).where(Server.id == server_id, Server.organization_id == organization_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound("server not found")
        return row

    async def org_ids(self, organization_id: str) -> list[str]:
        return list(
            (await self.session.execute(select(Server.id).where(Server.organization_id == organization_id))).scalars()
        )


class IncidentRepository(BaseRepository[Incident]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Incident)

    async def get_for_org(self, organization_id: str, incident_id: str) -> Incident:
        row = (
            await self.session.execute(
                select(Incident).where(Incident.id == incident_id, Incident.organization_id == organization_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound("incident not found")
        return row

    async def latest_active_for_server(
        self,
        server_id: str,
        active_statuses: tuple[str, ...],
        window_start: datetime,
    ) -> Incident | None:
        return (
            await self.session.execute(
                select(Incident)
                .where(
                    Incident.server_id == server_id,
                    Incident.status.in_(active_statuses),
                    Incident.last_seen_at >= window_start,
                )
                .order_by(Incident.last_seen_at.desc())
            )
        ).scalars().first()
