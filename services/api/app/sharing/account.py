"""Dietitian accounts for the web portal (INC-07): sign-up, sign-in and the share code.

The refresh token lives in an HttpOnly, SameSite=Strict cookie, so page scripts never see it and another site cannot
use it. The short-lived access token is returned in the body and the portal keeps it in memory only. The portal and the
API must be served from one origin (the development server proxies /api).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth import ratelimit
from app.auth.deps import DB
from app.auth.router import LoginIn, RefreshIn, RegisterIn, TokensOut, _audit, _email, _open_session, authenticate
from app.auth.router import refresh as refresh_tokens
from app.auth.security import hash_password, now
from app.common.errors import ApiError, ErrorBody
from app.core.config import get_settings
from app.db.models import Dietitian, Session, User
from app.sharing.access import Dt, audit, new_share_code, shown_code

router = APIRouter(prefix="/api/v1/dietitian", tags=["dietitian"])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (401, 403, 409, 422, 429)}
limited = [Depends(ratelimit.limit_auth_requests)]
COOKIE = "humantwin_portal"
COOKIE_PATH = "/api/v1/dietitian"


class DietitianRegisterIn(RegisterIn):
    license_number: str = Field(min_length=3, max_length=100)

    @field_validator("license_number")
    @classmethod
    def _licence(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("Enter your licence number.")
        return value.strip()


class PortalSessionOut(BaseModel):
    access_token: str
    expires_in: int = Field(description="Access-token lifetime in seconds")
    name: str
    license_number: str | None


class ShareCodeOut(BaseModel):
    share_code: str


async def _session(db: DB, response: Response, tokens: TokensOut) -> PortalSessionOut:
    s = get_settings()
    row = await db.scalar(select(Dietitian).where(Dietitian.user_id == tokens.user.user_id))
    if row is None:
        raise ApiError(403, "forbidden", "Only a dietitian account can use this.")
    response.set_cookie(
        COOKIE, tokens.refresh_token, max_age=s.refresh_token_days * 86400, path=COOKIE_PATH, httponly=True,
        samesite="strict", secure=s.app_env == "production",
    )  # fmt: skip
    response.headers["Cache-Control"] = "no-store"
    return PortalSessionOut(
        access_token=tokens.access_token, expires_in=tokens.expires_in, name=row.name,
        license_number=row.license_number,
    )  # fmt: skip


@router.post("/register", status_code=201, response_model=PortalSessionOut, responses=ERRORS, dependencies=limited)
async def register(body: DietitianRegisterIn, db: DB, response: Response) -> PortalSessionOut:
    """Create a dietitian account. The licence number is stored as entered; nobody verifies it in the MVP."""
    email = _email(body.email)
    taken = ApiError(409, "email_taken", "An account with this email already exists.", "email")
    if await db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise taken
    user = User(
        user_id=uuid.uuid4(), name=body.name, email=email, password_hash=hash_password(body.password), role="dietitian"
    )
    db.add(user)
    try:
        await db.flush()
        db.add(
            Dietitian(
                dietitian_id=uuid.uuid4(), name=body.name, email=email, license_number=body.license_number,
                user_id=user.user_id, share_code=await new_share_code(db),
            )
        )  # fmt: skip
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise taken from None
    tokens = await _open_session(db, user)
    _audit(db, user.user_id, "register_dietitian")
    await db.commit()
    return await _session(db, response, tokens)


@router.post("/login", response_model=PortalSessionOut, responses=ERRORS, dependencies=limited)
async def login(body: LoginIn, db: DB, response: Response) -> PortalSessionOut:
    user = await authenticate(db, body, "dietitian")
    tokens = await _open_session(db, user)
    _audit(db, user.user_id, "login")
    await db.commit()
    return await _session(db, response, tokens)


@router.post("/refresh", response_model=PortalSessionOut, responses=ERRORS, dependencies=limited)
async def refresh(
    db: DB, response: Response, token: Annotated[str | None, Cookie(alias=COOKIE)] = None
) -> PortalSessionOut:
    """A new access token from the cookie; the cookie is replaced each time."""
    if not token or not 20 <= len(token) <= 200:
        raise ApiError(401, "unauthorized", "Sign in again to continue.")
    return await _session(db, response, await refresh_tokens(RefreshIn(refresh_token=token), db))


@router.post("/logout", status_code=204, responses=ERRORS)
async def logout(me: Dt, db: DB) -> Response:
    session = await db.get(Session, me.session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = now()
    _audit(db, me.user_id, "logout")
    await db.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")
    return response


@router.get("/share-code", response_model=ShareCodeOut, responses=ERRORS)
async def share_code(me: Dt, db: DB) -> ShareCodeOut:
    """The code to give to a patient."""
    row = await db.get(Dietitian, me.dietitian_id)
    assert row is not None
    if row.share_code is None:
        row.share_code = await new_share_code(db)
        await db.commit()
    return ShareCodeOut(share_code=shown_code(row.share_code))


@router.post("/share-code/rotate", response_model=ShareCodeOut, responses=ERRORS)
async def rotate_share_code(me: Dt, db: DB) -> ShareCodeOut:
    """A new code. The old one stops working at once; people who already share are not affected."""
    row = await db.get(Dietitian, me.dietitian_id, with_for_update=True)
    assert row is not None
    row.share_code = await new_share_code(db)
    audit(db, me.user_id, "share_code_rotated", f"dietitian:{me.dietitian_id}")
    await db.commit()
    return ShareCodeOut(share_code=shown_code(row.share_code))
