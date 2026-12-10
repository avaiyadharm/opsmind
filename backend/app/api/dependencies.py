"""FastAPI dependencies: DB session, DI container, user/agent authentication, RBAC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import Container
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_token, hash_token, tokens_equal
from app.database.session import get_session
from app.models import Agent, Server
from app.repositories import ServerRepository

ROLE_RANK = {"viewer": 0, "operator": 1, "admin": 2}

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_container(request: Request) -> Container:
    return request.app.state.container


ContainerDep = Annotated[Container, Depends(get_container)]


@dataclass(frozen=True)
class CurrentUser:
    id: str
    organization_id: str
    role: str

    def can(self, role: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[role]


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized("missing bearer token")
    return authorization.split(" ", 1)[1].strip()


def user_from_token(token: str) -> CurrentUser:
    try:
        p = decode_token(token, "access")
    except jwt.ExpiredSignatureError as exc:
        raise Unauthorized("token expired") from exc
    except jwt.PyJWTError as exc:
        raise Unauthorized("invalid token") from exc
    if p.get("role") not in ROLE_RANK:
        raise Unauthorized("invalid role claim")
    return CurrentUser(p["sub"], p["org"], p["role"])


async def get_current_user(authorization: Annotated[str | None, Header()] = None) -> CurrentUser:
    return user_from_token(_bearer(authorization))


UserDep = Annotated[CurrentUser, Depends(get_current_user)]


def require_role(role: str):
    async def dep(user: UserDep) -> CurrentUser:
        if not user.can(role):
            raise Forbidden(f"requires role {role}")
        return user

    return dep


OperatorDep = Annotated[CurrentUser, Depends(require_role("operator"))]
AdminDep = Annotated[CurrentUser, Depends(require_role("admin"))]


@dataclass
class AgentPrincipal:
    agent: Agent
    server: Server


async def get_agent(session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> AgentPrincipal:
    """Agent auth header: ``Authorization: Agent <agent_id>:<token>``. Token compared by
    SHA-256 hash in constant time; revoked agents are rejected."""
    if not authorization or not authorization.startswith("Agent "):
        raise Unauthorized("missing agent credentials")
    try:
        agent_id, token = authorization[6:].strip().split(":", 1)
    except ValueError as exc:
        raise Unauthorized("malformed agent credentials") from exc
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.status != "active" or not tokens_equal(agent.token_hash, hash_token(token)):
        raise Unauthorized("invalid agent credentials")
    server = await session.get(Server, agent.server_id)
    if server is None:
        raise Unauthorized("agent server missing")
    return AgentPrincipal(agent, server)


AgentDep = Annotated[AgentPrincipal, Depends(get_agent)]


async def org_server(session: AsyncSession, user: CurrentUser, server_id: str) -> Server:
    """Fetch a server *scoped to the caller's organisation* (404, not 403, to avoid leaking existence)."""
    return await ServerRepository(session).get_for_org(user.organization_id, server_id)


def utcnow() -> datetime:
    return datetime.now(UTC)
