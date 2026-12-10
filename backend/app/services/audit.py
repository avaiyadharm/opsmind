from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def audit(session: AsyncSession, organization_id: str | None, user_id: str | None, action: str, resource_type: str,
          resource_id: str | None = None, **meta: Any) -> None:
    """Append an audit record to the current unit of work (committed with the action)."""
    session.add(AuditLog(organization_id=organization_id, user_id=user_id, action=action, resource_type=resource_type,
                         resource_id=resource_id, meta=meta))
