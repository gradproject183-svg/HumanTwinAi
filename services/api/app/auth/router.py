"""C2 Accounts and Access (UC01, FR01): register, sign in, refresh, sign out, current account."""

import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.auth import ratelimit
from app.auth.deps import DB, SignedIn
from app.auth.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    new_refresh_token,
    now,
    refresh_hash,
    verify_password,
)
from app.common.errors import ApiError, ErrorBody
from app.db.models import AuditEvent, DigitalTwin, HealthProfile, Session, User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
limited = [Depends(ratelimit.limit_auth_requests)]
ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorBody},
    401: {"model": ErrorBody},
    409: {"model": ErrorBody},
    429: {"model": ErrorBody},
}


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=10, max_length=200, description="At least 10 characters")

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter your name.")
        return value.strip()


class LoginIn(BaseModel):
    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)


class UserOut(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    role: Literal["user", "dietitian"]
    date_of_birth: date | None
    created_at: str


class TokensOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - the OAuth token type, not a secret
    expires_in: int = Field(description="Access-token lifetime in seconds")
    user: UserOut


def _user_out(user: User) -> UserOut:
    return UserOut(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        role=user.role,
        date_of_birth=user.date_of_birth,
        created_at=user.created_at.isoformat(),
    )


def _audit(db: DB, actor: uuid.UUID, action: str) -> None:
    db.add(AuditEvent(actor=str(actor), action=action, target=f"user:{actor}"))


async def _open_session(db: DB, user: User, replaces: Session | None = None) -> TokensOut:
    token, token_hash, expires = new_refresh_token()
    session = Session(
        session_id=uuid.uuid4(), user_id=user.user_id, refresh_hash=token_hash, created_at=now(), expires_at=expires
    )
    db.add(session)
    await db.flush()
    if replaces is not None:
        replaces.revoked_at = now()
        replaces.replaced_by = session.session_id
    access, seconds = create_access_token(user.user_id, user.role, session.session_id)
    return TokensOut(access_token=access, refresh_token=token, expires_in=seconds, user=_user_out(user))


def _email(value: str) -> str:
    return value.strip().lower()


@router.post("/register", status_code=201, response_model=TokensOut, responses=ERRORS, dependencies=limited)
async def register(body: RegisterIn, db: DB) -> TokensOut:
    """Create an account and sign in. Registration is idempotent by email: a second attempt returns 409."""
    email = _email(body.email)
    if await db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise ApiError(409, "email_taken", "An account with this email already exists. Sign in instead.", "email")
    user = User(user_id=uuid.uuid4(), name=body.name, email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(
            409, "email_taken", "An account with this email already exists. Sign in instead.", "email"
        ) from None
    db.add(HealthProfile(user_id=user.user_id))
    db.add(DigitalTwin(user_id=user.user_id, current_version=0))  # version 1 comes with the first profile save
    tokens = await _open_session(db, user)
    _audit(db, user.user_id, "register")
    await db.commit()
    return tokens


async def authenticate(db: DB, body: LoginIn, role: str) -> User:
    """Check email and password, then that the account belongs here. The role is named only after a right password."""
    email = _email(body.email)
    await ratelimit.check_login_failures(email)
    user = await db.scalar(select(User).where(User.email == email))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        await ratelimit.record_login_failure(email)
        raise ApiError(401, "invalid_credentials", "Email or password is not correct.")
    await ratelimit.clear_login_failures(email)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    if user.role != role:
        where = "Sign in on the dietitian portal." if user.role == "dietitian" else "Sign in in the HumanTwin app."
        raise ApiError(403, "wrong_account", f"This account is for a different place. {where}")
    return user


@router.post("/login", response_model=TokensOut, responses=ERRORS | {403: {"model": ErrorBody}}, dependencies=limited)
async def login(body: LoginIn, db: DB) -> TokensOut:
    user = await authenticate(db, body, "user")
    tokens = await _open_session(db, user)
    _audit(db, user.user_id, "login")
    await db.commit()
    return tokens


@router.post("/refresh", response_model=TokensOut, responses=ERRORS, dependencies=limited)
async def refresh(body: RefreshIn, db: DB) -> TokensOut:
    """Swap a refresh token for a new pair. Each refresh token works once; reusing an old one closes every session."""
    session = await db.scalar(
        select(Session).where(Session.refresh_hash == refresh_hash(body.refresh_token)).with_for_update()
    )
    if session is None or session.expires_at <= now():
        raise ApiError(401, "unauthorized", "Sign in again to continue.")
    if session.revoked_at is not None:
        # A used or revoked token came back: treat it as stolen and sign this account out everywhere.
        await db.execute(
            update(Session)
            .where(Session.user_id == session.user_id, Session.revoked_at.is_(None))
            .values(revoked_at=now())
        )
        _audit(db, session.user_id, "refresh_token_reuse")
        await db.commit()
        raise ApiError(401, "unauthorized", "Sign in again to continue.")
    user = await db.get(User, session.user_id)
    if user is None:
        raise ApiError(401, "unauthorized", "Sign in again to continue.")
    tokens = await _open_session(db, user, replaces=session)
    await db.commit()
    return tokens


@router.post("/logout", status_code=204, responses={401: {"model": ErrorBody}})
async def logout(me: SignedIn, db: DB) -> Response:
    """Sign out this device: its session closes, so its access and refresh tokens stop working at once."""
    session = await db.get(Session, me.session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = now()
    _audit(db, me.user_id, "logout")
    await db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=UserOut, responses={401: {"model": ErrorBody}})
async def whoami(me: SignedIn, db: DB) -> UserOut:
    user = await db.get(User, me.user_id)
    assert user is not None
    return _user_out(user)
