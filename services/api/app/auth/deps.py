"""Identity for protected endpoints (NFR07): a valid access token whose session is still open."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import decode_access_token, now
from app.common.errors import ApiError
from app.db.models import Session, User
from app.db.session import get_session

_bearer = HTTPBearer(auto_error=False, description="Access token from /api/v1/auth/login")


@dataclass(frozen=True)
class CurrentUser:
    user_id: uuid.UUID
    role: str
    session_id: uuid.UUID


def _unauthorized() -> ApiError:
    return ApiError(401, "unauthorized", "Sign in again to continue.")


async def signed_in(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_session)],
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    claims = decode_access_token(credentials.credentials)
    if claims is None:
        raise _unauthorized()
    try:
        user_id, session_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
    except (ValueError, TypeError):
        raise _unauthorized() from None
    session = await db.get(Session, session_id)
    if session is None or session.user_id != user_id or session.revoked_at is not None or session.expires_at <= now():
        raise _unauthorized()
    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return CurrentUser(user_id=user.user_id, role=user.role, session_id=session_id)


SignedIn = Annotated[CurrentUser, Depends(signed_in)]  # any role


async def current_user(user: SignedIn) -> CurrentUser:
    """The person whose twin this is. A dietitian account has no twin and cannot use these endpoints."""
    if user.role != "user":
        raise ApiError(403, "forbidden", "This account cannot use this feature.")
    return user


Me = Annotated[CurrentUser, Depends(current_user)]
DB = Annotated[AsyncSession, Depends(get_session)]


def require_role(role: str):  # type: ignore[no-untyped-def]
    async def _check(user: SignedIn) -> CurrentUser:
        if user.role != role:
            raise ApiError(403, "forbidden", "This account cannot use this feature.")
        return user

    return Depends(_check)
