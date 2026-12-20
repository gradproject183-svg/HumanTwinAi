"""Feedback on a suggestion (UC14, FR33, FR34): what the user did with it, kept with the suggestion it belongs to.

An answer changes the user's record and so the next request. It never changes the suggestion itself, and nothing is
trained on it. A changed answer keeps the earlier one.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.db.models import AgentResult, Feedback, FoodItem, HealthProfile, Meal, Preference, Recommendation, User
from app.meals.allergy import refuse_new_allergen
from app.meals.router import refuse_duplicate
from app.safety.signature import mentions
from app.twin.service import Source, record_change

router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (400, 401, 404, 409, 422)}

Answer = Literal["followed", "partly", "declined"]
FeedbackReason = Literal[
    "not_hungry", "no_time", "ate_something_else", "no_ingredients", "too_expensive", "dont_like", "other"
]
FoodName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class FeedbackIn(BaseModel):
    answer: Answer
    at: AwareDatetime = Field(description="When, with the phone's UTC offset")
    reasons: list[FeedbackReason] = Field(default=[], max_length=7)
    rating: int | None = Field(default=None, ge=1, le=5, description="Left out = not rated")
    comment: str | None = Field(default=None, max_length=500)
    dislikes: list[FoodName] = Field(default=[], max_length=10, description="Foods of this meal to add to dislikes")
    add_to_log: bool = Field(default=False, description="Also log the meal with the portions shown (followed only)")

    @field_validator("at")
    @classmethod
    def _not_future(cls, value: datetime) -> datetime:
        if value > datetime.now(UTC) + timedelta(minutes=10):
            raise ValueError("The time is in the future.")
        return value

    @model_validator(mode="after")
    def _log_only_when_followed(self) -> "FeedbackIn":
        if self.add_to_log and self.answer != "followed":
            raise ValueError(
                "Only a meal you ate as suggested can be logged with its portions. Add it by hand instead."
            )
        return self


class FeedbackOut(BaseModel):
    feedback_id: uuid.UUID
    answer: Answer
    reasons: list[FeedbackReason]
    rating: int | None
    comment: str | None
    event_time: datetime
    meal_id: uuid.UUID | None = Field(description="The meal logged with this answer")


class FeedbackSavedOut(BaseModel):
    twin_version: int | None
    feedback: FeedbackOut
    dislikes_added: list[str]


def feedback_out(f: Feedback) -> FeedbackOut:
    return FeedbackOut(
        feedback_id=f.feedback_id, answer=f.adherence_status, reasons=f.reason.split(",") if f.reason else [],
        rating=f.rating, comment=f.comment, event_time=f.event_time, meal_id=f.meal_id,
    )  # fmt: skip


async def current_feedback(db: AsyncSession, recommendation_id: uuid.UUID) -> Feedback | None:
    row: Feedback | None = await db.scalar(
        select(Feedback).where(Feedback.recommendation_id == recommendation_id, Feedback.replaced_by.is_(None))
    )
    return row


async def _add_dislikes(db: AsyncSession, user_id: uuid.UUID, terms: list[str]) -> list[Preference]:
    profile_id = await db.scalar(select(HealthProfile.profile_id).where(HealthProfile.user_id == user_id))
    have = {
        v.casefold()
        for v in await db.scalars(
            select(Preference.value).where(
                Preference.profile_id == profile_id, Preference.type == "dislike", Preference.valid_to.is_(None)
            )
        )
    }
    rows = []
    for term in terms:
        if term.casefold() not in have:
            have.add(term.casefold())
            rows.append(
                Preference(
                    preference_id=uuid.uuid4(), profile_id=profile_id, type="dislike", value=term, is_mandatory=False
                )
            )
    db.add_all(rows)
    return rows


async def _log_meal(db: AsyncSession, user_id: uuid.UUID, body: FeedbackIn, meal: dict[str, Any], kind: Any) -> Meal:
    """The meal exactly as it was shown: the same foods and grams."""
    row = Meal(
        meal_id=uuid.uuid4(), user_id=user_id, meal_time=body.at, local_date=body.at.date(),
        entry_time=datetime.now(UTC), source="recommendation", confirmation_status="confirmed", meal_type=kind,
    )  # fmt: skip
    db.add(row)
    await db.flush()
    for seq, item in enumerate(meal["items"]):
        grams = Decimal(str(item["grams"]))
        db.add(
            FoodItem(
                food_item_id=uuid.uuid4(), meal_id=row.meal_id, food_id=uuid.UUID(item["food_id"]), quantity=grams,
                unit="g", confirmed_grams=grams, confirmation_status="confirmed", seq=seq,
            )
        )  # fmt: skip
    return row


@router.post("/{recommendation_id}/feedback", status_code=201, response_model=FeedbackSavedOut, responses=ERRORS)
async def give_feedback(
    recommendation_id: uuid.UUID, body: FeedbackIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)
) -> FeedbackSavedOut:
    """Say whether a suggestion was followed. Answering again replaces the earlier answer, which is kept."""

    async def work() -> FeedbackSavedOut:
        await db.execute(select(User.user_id).where(User.user_id == me.user_id).with_for_update())
        rec = await db.scalar(
            select(Recommendation).where(
                Recommendation.recommendation_id == recommendation_id, Recommendation.user_id == me.user_id
            )
        )
        if rec is None:
            raise ApiError(404, "not_found", "This recommendation does not exist.")
        result = await db.scalar(
            select(AgentResult.payload).where(
                AgentResult.recommendation_id == recommendation_id, AgentResult.role == "coordinator"
            )
        )
        meal = (result or {}).get("meal")
        if rec.status not in ("RELEASED", "OUTDATED") or meal is None:
            raise ApiError(
                409, "nothing_to_answer", "This request did not end with a meal, so there is nothing to rate."
            )
        if body.at < rec.created_at - timedelta(minutes=10):
            raise ApiError(422, "validation_error", "The time is before the suggestion was made.", "at")
        names = [meal["name"], *(i["name"] for i in meal["items"])]
        for term in body.dislikes:
            if not mentions(term, names):
                raise ApiError(422, "validation_error", f"This meal has no {term}.", "dislikes")

        old = await current_feedback(db, recommendation_id)
        comment = (body.comment or "").strip() or None
        reasons = ",".join(sorted(set(body.reasons))) or None
        added = await _add_dislikes(db, me.user_id, body.dislikes)
        new_meal = None
        if body.add_to_log:
            logged = await db.get(Meal, old.meal_id) if old is not None and old.meal_id else None
            if logged is None or logged.deleted_at is not None:  # a second "I ate this" logs the meal once
                try:
                    await refuse_duplicate(db, me.user_id, body.at, {uuid.UUID(i["food_id"]) for i in meal["items"]})
                except ApiError as exc:
                    text = "This meal is already in your log around this time. Choose not to add it, then save."
                    raise ApiError(409, exc.code, text, "add_to_log") from exc
                if rec.status == "OUTDATED":
                    await refuse_new_allergen(db, me.user_id, {uuid.UUID(i["food_id"]) for i in meal["items"]})
                kind = (rec.model_config_used or {})["request"].get("meal_type")
                new_meal = await _log_meal(db, me.user_id, body, meal, kind)
        if (
            old is not None
            and not added
            and new_meal is None
            and (old.adherence_status, old.reason, old.rating, old.comment)
            == (body.answer, reasons, body.rating, comment)
        ):
            return FeedbackSavedOut(twin_version=None, feedback=feedback_out(old), dislikes_added=[])
        row = Feedback(
            feedback_id=uuid.uuid4(), user_id=me.user_id, recommendation_id=recommendation_id,
            adherence_status=body.answer, reason=reasons, rating=body.rating, comment=comment, event_time=body.at,
            meal_id=new_meal.meal_id if new_meal else old.meal_id if old else None,
        )  # fmt: skip
        db.add(row)
        await db.flush()
        sources = [Source("feedback", row.feedback_id), *(Source("preference", p.preference_id) for p in added)]
        if new_meal is not None:
            sources.append(Source("meal", new_meal.meal_id))
        if old is not None:
            old.replaced_by = row.feedback_id
            sources.append(Source("feedback", old.feedback_id))
        reason = "Feedback changed" if old is not None else "Feedback on a suggestion"
        state = await record_change(db, me.user_id, reason, sources, force=True)
        return FeedbackSavedOut(
            twin_version=state.version if state else None, feedback=feedback_out(row),
            dislikes_added=[p.value for p in added],
        )  # fmt: skip

    return await run_once(
        db, user_id=me.user_id, endpoint=f"POST /recommendations/{recommendation_id}/feedback", key=key,
        payload=body.model_dump(mode="json"), model=FeedbackSavedOut, work=work,
    )  # fmt: skip
