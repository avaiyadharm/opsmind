"""Registration, login, refresh-token rotation and logout."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import Conflict, Unauthorized
from app.core.security import create_access_token, hash_password, hash_token, new_opaque_token, utcnow, verify_password
from app.database.base import new_id
from app.models import Membership, Organization, RefreshToken, User
from app.services.audit import audit

# Constant dummy hash so login timing doesn't reveal whether an email exists
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password-1")


async def register(session: AsyncSession, name: str, email: str, password: str, org_name: str | None) -> User:
    if (await session.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise Conflict("email already registered")
    org_name = org_name or f"{name}'s organization"
    if (await session.execute(select(Organization).where(Organization.name == org_name))).scalar_one_or_none():
        raise Conflict("organization name taken")
    org = Organization(name=org_name)
    user = User(name=name, email=email, password_hash=hash_password(password), role="admin")
    session.add_all([org, user])
    await session.flush()
    session.add(Membership(organization_id=org.id, user_id=user.id, role="admin"))
    audit(session, org.id, user.id, "user.register", "user", user.id)
    await session.commit()
    return user


async def primary_membership(session: AsyncSession, user_id: str) -> Membership:
    m = (await session.execute(select(Membership).where(Membership.user_id == user_id)
                               .order_by(Membership.organization_id))).scalars().first()
    if m is None:
        raise Unauthorized("user has no organization")
    return m


async def issue_tokens(session: AsyncSession, user: User, org_id: str, role: str, family: str | None = None) -> dict:
    s = get_settings()
    refresh = new_opaque_token()
    session.add(RefreshToken(user_id=user.id, organization_id=org_id, token_hash=hash_token(refresh),
                             family=family or new_id(), expires_at=utcnow() + timedelta(days=s.refresh_token_days)))
    await session.commit()
    return {"access_token": create_access_token(user.id, org_id, role), "refresh_token": refresh,
            "token_type": "bearer", "expires_in": s.access_token_minutes * 60}


async def login(session: AsyncSession, email: str, password: str) -> dict:
    user = (await session.execute(select(User).where(User.email == email.strip().lower()))).scalar_one_or_none()
    if user is None:
        verify_password(password, _DUMMY_HASH)
        raise Unauthorized("invalid email or password")
    if not verify_password(password, user.password_hash) or not user.is_active:
        audit(session, None, user.id, "user.login_failed", "user", user.id)
        await session.commit()
        raise Unauthorized("invalid email or password")
    m = await primary_membership(session, user.id)
    audit(session, m.organization_id, user.id, "user.login", "user", user.id)
    return await issue_tokens(session, user, m.organization_id, m.role)


async def refresh(session: AsyncSession, token: str) -> dict:
    """Rotation with reuse detection: a revoked token being presented again means it
    was stolen (or replayed) -> revoke the whole token family."""
    rt = (await session.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)))).scalar_one_or_none()
    if rt is None:
        raise Unauthorized("invalid refresh token")
    if rt.revoked:
        await session.execute(update(RefreshToken).where(RefreshToken.family == rt.family).values(revoked=True))
        audit(session, rt.organization_id, rt.user_id, "auth.refresh_reuse_detected", "user", rt.user_id)
        await session.commit()
        raise Unauthorized("refresh token reuse detected; session revoked")
    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=utcnow().tzinfo)
    if exp < utcnow():
        raise Unauthorized("refresh token expired")
    user = await session.get(User, rt.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("user disabled")
    rt.revoked = True
    m = (await session.execute(select(Membership).where(Membership.user_id == user.id,
                                                        Membership.organization_id == rt.organization_id))).scalar_one_or_none()
    if m is None:
        raise Unauthorized("membership revoked")
    return await issue_tokens(session, user, rt.organization_id, m.role, family=rt.family)


async def logout(session: AsyncSession, token: str | None, user_id: str | None = None) -> None:
    if token:
        rt = (await session.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)))).scalar_one_or_none()
        if rt:
            await session.execute(update(RefreshToken).where(RefreshToken.family == rt.family).values(revoked=True))
    elif user_id:
        await session.execute(update(RefreshToken).where(RefreshToken.user_id == user_id).values(revoked=True))
    await session.commit()
