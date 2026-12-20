"""Privacy facts for the notice, and account deletion (NFR09, INC-08).

Deletion is immediate and permanent. Photos are deleted first: if storage does not answer, nothing in the database is
touched and the user can try again, so no photo is ever left behind without an owner. Every table that holds records
of a person follows the user row (ON DELETE CASCADE) except three, which have no foreign key and are deleted here:
stored replies of requests (they contain health records), jobs, and the sign-in log. One anonymous audit entry stays.
"""

import asyncio
import logging
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select

from app.account.photos import delete_photos
from app.auth import ratelimit
from app.auth.deps import DB, Me
from app.auth.security import verify_password
from app.common.errors import ApiError, ErrorBody
from app.core.config import get_settings
from app.db.models import AuditEvent, Feedback, IdempotencyKey, Job, Meal, Recommendation, SimulationRun, User
from app.jobs import queue

router = APIRouter(prefix="/api/v1", tags=["account"])
log = logging.getLogger("humantwin.account")
NOTICE_DATE = "2026-12-20"  # change it whenever the notice in the app or a fact below changes
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (401, 403, 429, 503)}


class PrivacyOut(BaseModel):
    updated: str = Field(description="Date of this version of the notice")
    photo_analysis: Literal["off", "own_server", "cloud"] = Field(description="Where a meal photo is analysed")
    photo_provider: str | None = Field(description="The outside company that receives photos, if any")
    sentence_reading: Literal["off", "own_server", "cloud"] = Field(
        description="Where a quick-add sentence goes when the fixed rules cannot read it"
    )
    sentence_provider: str | None = Field(description="The outside company that receives such sentences, if any")
    draft_photo_hours: int = Field(description="Photos of meals never confirmed are deleted after this")
    contact: str | None = Field(description="Who to ask about personal data, or null when the team has not set it")


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=200, description="The account's password, asked again")


@router.get("/privacy", response_model=PrivacyOut)
async def privacy() -> PrivacyOut:
    """The facts of the privacy notice that depend on this server's settings. No sign-in needed."""
    s = get_settings()
    where: dict[str, Literal["off", "own_server", "cloud"]] = {"none": "off", "ollama": "own_server", "groq": "cloud"}
    reader = s.llm_provider or "none" if s.llm_enabled else "none"
    return PrivacyOut(
        updated=NOTICE_DATE,
        photo_analysis=where[s.meal_analyzer],
        photo_provider="Groq" if s.meal_analyzer == "groq" else None,
        sentence_reading=where[reader],
        sentence_provider="Groq" if reader == "groq" else None,
        draft_photo_hours=s.draft_photo_hours,
        contact=s.privacy_contact,
    )


@router.post(
    "/account/delete", status_code=204, responses=ERRORS, dependencies=[Depends(ratelimit.limit_auth_requests)]
)
async def delete_account(body: DeleteAccountIn, me: Me, db: DB) -> Response:
    """Delete the signed-in account and everything recorded for it, now and for good. Needs the password again.
    A wrong password is 403, so the app does not treat it as an ended session."""
    user = await db.scalar(select(User).where(User.user_id == me.user_id).with_for_update())
    if user is None:
        raise ApiError(401, "unauthorized", "Sign in again to continue.")
    email = user.email
    await ratelimit.check_login_failures(email)
    if not verify_password(user.password_hash, body.password):
        await ratelimit.record_login_failure(email)
        raise ApiError(403, "wrong_password", "The password is not correct. Nothing was deleted.", "password")

    photos = (await db.execute(select(Meal.photo_key, Meal.confirmation_status).where(
        Meal.user_id == me.user_id, Meal.photo_key.is_not(None)
    ))).all()  # fmt: skip
    try:
        await asyncio.to_thread(delete_photos, sorted({key for key, _ in photos if key}))
    except Exception:
        log.exception("photos not deleted")
        raise ApiError(
            503,
            "storage_unavailable",
            "Your photos could not be deleted right now, so your account was kept. Try again.",
        ) from None

    uid = str(me.user_id)
    await db.execute(delete(IdempotencyKey).where(IdempotencyKey.user_id == me.user_id))
    await db.execute(delete(Job).where(Job.user_id == me.user_id))
    await db.execute(delete(AuditEvent).where(or_(AuditEvent.actor == uid, AuditEvent.target == f"user:{uid}")))
    # These rows point at each other as well as at the user, so the order matters: the plain cascade from the user row
    # fails on a recommendation that a dietitian has reviewed.
    for table in (Feedback, Recommendation, SimulationRun):
        await db.execute(delete(table).where(table.user_id == me.user_id))
    await db.execute(delete(User).where(User.user_id == me.user_id))
    db.add(AuditEvent(actor="deleted account", action="account_deleted", target="user"))  # no id: nobody to trace
    await db.commit()

    await ratelimit.clear_login_failures(email)
    drafts = sorted({key for key, status in photos if key and status == "draft"})
    if drafts:  # an upload link handed out just before can still be used until it expires: sweep once more after that
        try:
            wait = timedelta(seconds=get_settings().signed_url_seconds + 60)
            await asyncio.to_thread(
                lambda: queue.get_queue().enqueue_in(wait, "app.account.photos.delete_photos", drafts)
            )
        except Exception:
            log.warning("second photo sweep not scheduled")
    return Response(status_code=204)
