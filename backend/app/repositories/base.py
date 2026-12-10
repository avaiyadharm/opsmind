"""Generic repository base class separating persistence from domain logic."""

from __future__ import annotations

from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

ModelT = TypeVar("ModelT")


class BaseRepository(Generic[ModelT]):
    """Async SQLAlchemy repository providing typed persistence primitives."""

    def __init__(self, session: AsyncSession, model: type[ModelT]) -> None:
        self.session = session
        self.model = model

    async def get(self, entity_id: str) -> ModelT | None:
        return await self.session.get(self.model, entity_id)

    def add(self, entity: ModelT) -> ModelT:
        self.session.add(entity)
        return entity

    async def delete(self, entity: ModelT) -> None:
        await self.session.delete(entity)

    async def paginate(
        self,
        stmt: Select[tuple[ModelT]],
        page: int,
        page_size: int,
    ) -> tuple[list[ModelT], int]:
        total = (await self.session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await self.session.execute(stmt.offset((page - 1) * page_size).limit(page_size))
        ).scalars().all()
        return list(rows), int(total)
