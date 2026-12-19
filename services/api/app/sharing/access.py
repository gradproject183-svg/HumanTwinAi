"""Who may see what (FR36, NFR07): the one place that decides whether a dietitian may read a person's records.

Every dietitian request asks here again, so a revoked permission stops working on the very next request.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import Depends
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, SignedIn
from app.common.errors import ApiError
from app.db.models import AuditEvent, Dietitian, SharingPermission

Scope = Literal["profile", "meals", "daily_records", "medications", "recommendations"]
_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: the code is read aloud and typed


@dataclass(frozen=True)
class CurrentDietitian:
    user_id: uuid.UUID
    dietitian_id: uuid.UUID
    session_id: uuid.UUID
    name: str


async def current_dietitian(user: SignedIn, db: DB) -> CurrentDietitian:
    row = await db.scalar(select(Dietitian).where(Dietitian.user_id == user.user_id))
    if user.role != "dietitian" or row is None:
        raise ApiError(403, "forbidden", "Only a dietitian account can use this.")
    return CurrentDietitian(user.user_id, row.dietitian_id, user.session_id, row.name)


Dt = Annotated[CurrentDietitian, Depends(current_dietitian)]


def not_shared() -> ApiError:
    """The same answer for "never shared", "revoked", "not this part" and "no such person"."""
    return ApiError(403, "not_shared", "This is not shared with you, or the person stopped sharing it.")


async def active_permission(
    db: AsyncSession, dietitian_id: uuid.UUID, user_id: uuid.UUID, scope: Scope | None = None, *, hold: bool = False
) -> SharingPermission:
    """The active permission, or 403. `hold` keeps it from being revoked until this transaction ends."""
    query = select(SharingPermission).where(
        SharingPermission.dietitian_id == dietitian_id,
        SharingPermission.user_id == user_id,
        SharingPermission.status == "active",
    )
    row: SharingPermission | None = await db.scalar(query.with_for_update(read=True) if hold else query)
    if row is None or (scope is not None and scope not in row.scopes):
        raise not_shared()
    return row


def audit(db: AsyncSession, actor: uuid.UUID, action: str, target: str) -> None:
    db.add(AuditEvent(actor=str(actor), action=action, target=target))


async def new_share_code(db: AsyncSession) -> str:
    while True:
        code = "".join(secrets.choice(_LETTERS) for _ in range(8))
        if await db.scalar(select(Dietitian.dietitian_id).where(Dietitian.share_code == code)) is None:
            return code


def shown_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def typed_code(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch.isalnum())


async def end_access_for_account(db: AsyncSession, user_id: uuid.UUID) -> int:
    """For account deletion (NFR09): end every active share of this account, as the person or as the dietitian.

    Call it first, in the same transaction as the deletion; it does not commit. A dietitian's share code stops working
    too. Returns how many shares were ended.
    """
    dietitian = await db.scalar(select(Dietitian).where(Dietitian.user_id == user_id))
    mine = SharingPermission.user_id == user_id
    rows = (
        await db.scalars(
            select(SharingPermission)
            .where(
                or_(mine, SharingPermission.dietitian_id == dietitian.dietitian_id) if dietitian else mine,
                SharingPermission.status == "active",
            )
            .with_for_update()
        )
    ).all()
    for row in rows:
        row.status, row.revoked_at = "revoked", datetime.now(UTC)
    if dietitian is not None:
        dietitian.share_code = None
    audit(db, user_id, "sharing_ended_by_account_deletion", f"user:{user_id}")
    await db.flush()
    return len(rows)
