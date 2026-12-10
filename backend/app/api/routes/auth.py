from __future__ import annotations

from fastapi import APIRouter, Cookie, Request, Response
from sqlalchemy import select

from app.api.dependencies import SessionDep, UserDep
from app.core.config import get_settings
from app.core.errors import Unauthorized
from app.models import Organization, User
from app.schemas.auth import LoginIn, MeOut, RefreshIn, RegisterIn, TokenOut, UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "opsmind_refresh"


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie(COOKIE, token, httponly=True, secure=s.env == "production", samesite="lax",
                    max_age=s.refresh_token_days * 86400, path="/api/v1/auth")


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterIn, session: SessionDep):
    return await auth_service.register(session, body.name, body.email, body.password, body.organization_name)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: SessionDep, response: Response):
    tokens = await auth_service.login(session, body.email, body.password)
    _set_cookie(response, tokens["refresh_token"])
    return tokens


@router.post("/refresh", response_model=TokenOut)
async def refresh(session: SessionDep, response: Response, body: RefreshIn | None = None,
                  opsmind_refresh: str | None = Cookie(None)):
    token = (body.refresh_token if body else None) or opsmind_refresh
    if not token:
        raise Unauthorized("missing refresh token")
    tokens = await auth_service.refresh(session, token)
    _set_cookie(response, tokens["refresh_token"])
    return tokens


@router.post("/logout", status_code=204)
async def logout(request: Request, session: SessionDep, response: Response, body: RefreshIn | None = None,
                 opsmind_refresh: str | None = Cookie(None)):
    await auth_service.logout(session, (body.refresh_token if body else None) or opsmind_refresh)
    response.delete_cookie(COOKIE, path="/api/v1/auth")
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
async def me(user: UserDep, session: SessionDep):
    u = await session.get(User, user.id)
    org = await session.get(Organization, user.organization_id)
    if u is None or org is None:
        raise Unauthorized("user not found")
    return MeOut(user=UserOut.model_validate(u), organization_id=org.id, organization_name=org.name, role=user.role)


@router.get("/organizations")
async def organizations(user: UserDep, session: SessionDep):
    from app.models import Membership

    rows = (await session.execute(select(Organization, Membership.role).join(Membership).where(Membership.user_id == user.id))).all()
    return [{"id": o.id, "name": o.name, "role": r, "current": o.id == user.organization_id} for o, r in rows]
