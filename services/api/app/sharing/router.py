"""Sharing, the user's side (UC22, FR36): find a dietitian by share code, choose what to share, list, stop."""

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.auth.ratelimit import limit_share_codes
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.db.models import Dietitian, SharingPermission
from app.db.models.enums import SHARING_SCOPES
from app.sharing.access import Scope, audit, typed_code

router = APIRouter(prefix="/api/v1/sharing", tags=["sharing"])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (400, 401, 403, 404, 409, 422, 429)}


class ShareCodeIn(BaseModel):
    share_code: str = Field(min_length=4, max_length=40)


class ShareIn(ShareCodeIn):
    scopes: list[Scope] = Field(min_length=1, max_length=5)

    @field_validator("scopes")
    @classmethod
    def _ordered(cls, value: list[Scope]) -> list[Scope]:
        return [s for s in SHARING_SCOPES if s in value]


class DietitianOut(BaseModel):
    name: str
    license_number: str | None = Field(description="As the dietitian entered it; HumanTwin has not verified it")


class PermissionOut(BaseModel):
    permission_id: uuid.UUID
    dietitian: DietitianOut
    scopes: list[Scope]
    status: Literal["active", "revoked"]
    granted_at: datetime
    revoked_at: datetime | None


def _out(row: SharingPermission, d: Dietitian) -> PermissionOut:
    return PermissionOut(
        permission_id=row.permission_id, dietitian=DietitianOut(name=d.name, license_number=d.license_number),
        scopes=row.scopes, status=row.status, granted_at=row.granted_at, revoked_at=row.revoked_at,
    )  # fmt: skip


async def _by_code(db: AsyncSession, user_id: uuid.UUID, text: str) -> Dietitian:
    await limit_share_codes(user_id)
    row: Dietitian | None = await db.scalar(
        select(Dietitian).where(Dietitian.share_code == typed_code(text), Dietitian.user_id.is_not(None))
    )
    if row is None:
        raise ApiError(404, "unknown_share_code", "No dietitian has this code. Ask for the current one.", "share_code")
    return row


@router.post("/lookup", response_model=DietitianOut, responses=ERRORS)
async def lookup(body: ShareCodeIn, me: Me, db: DB) -> DietitianOut:
    """Who this code belongs to, so the user can check the name before sharing. Shares nothing."""
    row = await _by_code(db, me.user_id, body.share_code)
    return DietitianOut(name=row.name, license_number=row.license_number)


@router.post("", status_code=201, response_model=PermissionOut, responses=ERRORS)
async def share(body: ShareIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> PermissionOut:
    """Share the chosen parts. Sharing again with the same dietitian replaces the choice; the old one is kept."""

    async def work() -> PermissionOut:
        d = await _by_code(db, me.user_id, body.share_code)
        old = await db.scalar(
            select(SharingPermission)
            .where(
                SharingPermission.user_id == me.user_id,
                SharingPermission.dietitian_id == d.dietitian_id,
                SharingPermission.status == "active",
            )
            .with_for_update()
        )
        if old is not None:
            if old.scopes == body.scopes:
                return _out(old, d)
            old.status, old.revoked_at = "revoked", datetime.now(UTC)
            await db.flush()
        row = SharingPermission(
            permission_id=uuid.uuid4(), user_id=me.user_id, dietitian_id=d.dietitian_id, scopes=list(body.scopes),
            status="active",
        )  # fmt: skip
        db.add(row)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise ApiError(409, "already_changing", "This was just changed from another device. Look again.") from None
        audit(db, me.user_id, "share_granted", f"permission:{row.permission_id}")
        return _out(row, d)

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /sharing", key=key, payload=body.model_dump(mode="json"),
        model=PermissionOut, work=work,
    )  # fmt: skip


@router.get("", response_model=list[PermissionOut], responses=ERRORS)
async def list_shares(me: Me, db: DB) -> list[PermissionOut]:
    """Active shares first, then the ended ones, newest first."""
    rows = await db.execute(
        select(SharingPermission, Dietitian)
        .join(Dietitian, Dietitian.dietitian_id == SharingPermission.dietitian_id)
        .where(SharingPermission.user_id == me.user_id)
        .order_by(SharingPermission.status, SharingPermission.granted_at.desc())
    )
    return [_out(p, d) for p, d in rows.all()]


@router.post("/{permission_id}/revoke", response_model=PermissionOut, responses=ERRORS)
async def revoke(permission_id: uuid.UUID, me: Me, db: DB) -> PermissionOut:
    """Stop sharing. It works from the dietitian's next request on. Revoking twice changes nothing more."""
    row = await db.scalar(
        select(SharingPermission)
        .where(SharingPermission.permission_id == permission_id, SharingPermission.user_id == me.user_id)
        .with_for_update()
    )
    if row is None:
        raise ApiError(404, "not_found", "This share does not exist.")
    if row.status == "active":
        row.status, row.revoked_at = "revoked", datetime.now(UTC)
        audit(db, me.user_id, "share_revoked", f"permission:{row.permission_id}")
        await db.commit()
    d = await db.get(Dietitian, row.dietitian_id)
    assert d is not None
    return _out(row, d)
