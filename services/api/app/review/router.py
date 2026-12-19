"""Review endpoints (UC23, FR37) and the portal's read-only view of shared records (FR36)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.db.models import DailyRecord, Meal, Medication, ProfessionalReview, Recommendation, SharingPermission, User
from app.meals.router import MealOut, _meal_out
from app.nutrition.intake import current_meals, items_by_meal
from app.profile.router import load_profile
from app.profile.schemas import AllergyOut, Declared, GoalOut, LabOut, PreferenceOut, Sex
from app.recommend.roles import CataloguePlanner
from app.recommend.router import RecommendationOut, _out
from app.records.daily import RecordOut, _outs
from app.records.lifestyle import current_records
from app.records.medications import MedicationOut
from app.records.medications import _out as medication_out
from app.review.service import RevisedItem, check_revision, known_foods, may_try_again, review_of
from app.review.views import Decision, ReviewOut, RevisionStatus, limited, review_out
from app.safety.signature import mentions
from app.sharing.access import CurrentDietitian, Dt, Scope, active_permission, audit, not_shared
from app.twin.service import get_twin

router = APIRouter(prefix="/api/v1", tags=["review"])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (400, 401, 403, 404, 409, 422)}
WINDOW_DAYS = 30  # how far back a share reaches; the app says so before the user shares


class PatientOut(BaseModel):
    user_id: uuid.UUID
    name: str
    scopes: list[Scope]
    granted_at: datetime


class SharedProfileOut(BaseModel):
    """The profile without the email, location and budget, which a review does not need."""

    date_of_birth: date | None
    sex: Sex | None
    height_cm: float | None
    weight_kg: float | None
    allergies_declared: Declared
    allergies: list[AllergyOut]
    conditions_declared: Declared
    conditions: list[str]
    dietary_rules: list[str]
    likes: list[str]
    dislikes: list[str]
    goals: list[GoalOut]
    labs: list[LabOut]
    unknown: list[str] = Field(description="Parts the person has not filled in: unknown, not none")


class SharedRecommendationOut(BaseModel):
    patient_id: uuid.UUID
    patient_name: str
    recommendation: RecommendationOut
    review: ReviewOut | None
    can_review: bool


class SharedRecordsOut(BaseModel):
    """Only the part that was asked for is filled in."""

    scope: Scope
    since: date | None = Field(description="First day covered; null when the part has no period")
    profile: SharedProfileOut | None = None
    meals: list[MealOut] | None = None
    daily_records: list[RecordOut] | None = None
    medications: list[MedicationOut] | None = None
    recommendations: list[SharedRecommendationOut] | None = None


class RevisedItemIn(BaseModel):
    food_id: uuid.UUID
    grams: float = Field(gt=0, le=2000, allow_inf_nan=False)


class ReviewIn(BaseModel):
    decision: Decision
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    revised_items: list[RevisedItemIn] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def _items_only_for_a_revision(self) -> Self:
        if (self.decision == "revise") != (self.revised_items is not None):
            raise ValueError("Send the revised foods with a revision, and only then.")
        return self


class ReviewSavedOut(BaseModel):
    """Small on purpose: the copy kept for retries must not hold the person's details after access ends."""

    review_id: uuid.UUID
    recommendation_id: uuid.UUID
    decision: Decision
    revision_status: RevisionStatus | None


class CheckableFoodOut(BaseModel):
    food_id: uuid.UUID
    name: str
    food_name: str


def _since() -> datetime:
    return datetime.now(UTC) - timedelta(days=WINDOW_DAYS)


def _recent(user_ids: list[uuid.UUID]) -> Select[Recommendation]:
    return select(Recommendation).where(
        Recommendation.user_id.in_(user_ids),
        Recommendation.created_at >= _since(),
        Recommendation.status.in_(("RELEASED", "OUTDATED")),
    )


async def _shared_rec(
    db: AsyncSession, me: CurrentDietitian, rec: Recommendation, name: str, scopes: list[str]
) -> SharedRecommendationOut:
    review = await review_of(db, rec.recommendation_id)
    return SharedRecommendationOut(
        patient_id=rec.user_id,
        patient_name=name,
        recommendation=limited(await _out(db, rec), scopes),
        review=await review_out(db, review, rec.user_id, scopes) if review else None,
        can_review=rec.status == "RELEASED" and (review is None or may_try_again(review, me.dietitian_id)),
    )


async def _name(db: AsyncSession, user_id: uuid.UUID) -> str:
    return str(await db.scalar(select(User.name).where(User.user_id == user_id)) or "")


async def _sharing_with(db: AsyncSession, dietitian_id: uuid.UUID) -> list[tuple[SharingPermission, str]]:
    rows = await db.execute(
        select(SharingPermission, User.name)
        .join(User, User.user_id == SharingPermission.user_id)
        .where(SharingPermission.dietitian_id == dietitian_id, SharingPermission.status == "active")
        .order_by(User.name, SharingPermission.granted_at)
    )
    return [(p, n) for p, n in rows.all()]


# ---- The dietitian's side ------------------------------------------------------------------------------------------


@router.get("/dietitian/patients", response_model=list[PatientOut], responses=ERRORS)
async def patients(me: Dt, db: DB) -> list[PatientOut]:
    """People who share something with this dietitian now."""
    return [
        PatientOut(user_id=p.user_id, name=n, scopes=p.scopes, granted_at=p.granted_at)
        for p, n in await _sharing_with(db, me.dietitian_id)
    ]


async def _profile(db: AsyncSession, user_id: uuid.UUID) -> SharedProfileOut:
    p = await load_profile(db, user_id)

    def values(rows: list[PreferenceOut]) -> list[str]:
        return [r.value for r in rows]

    return SharedProfileOut(
        date_of_birth=p.date_of_birth,
        sex=p.sex,
        height_cm=p.height_cm,
        weight_kg=p.weight.value_kg if p.weight else None,
        allergies_declared=p.allergies_declared,
        allergies=p.allergies,
        conditions_declared=p.conditions_declared,
        conditions=[c.name for c in p.conditions],
        dietary_rules=values(p.preferences.get("dietary_rule", [])),
        likes=values(p.preferences.get("like", [])),
        dislikes=values(p.preferences.get("dislike", [])),
        goals=p.goals,
        labs=p.labs,
        unknown=p.unknown,
    )


@router.get("/dietitian/patients/{user_id}/records", response_model=SharedRecordsOut, responses=ERRORS)
async def shared_records(user_id: uuid.UUID, scope: Annotated[Scope, Query()], me: Dt, db: DB) -> SharedRecordsOut:
    """One shared part, read-only. Meals, daily records and suggestions cover the last 30 days."""
    permission = await active_permission(db, me.dietitian_id, user_id, scope)
    since = _since().date()
    out = SharedRecordsOut(scope=scope, since=None if scope in ("profile", "medications") else since)
    if scope == "profile":
        out.profile = await _profile(db, user_id)
    elif scope == "meals":
        query = current_meals(user_id).where(Meal.local_date >= since).order_by(Meal.meal_time.desc())
        meals = (await db.scalars(query)).all()
        items = await items_by_meal(db, [m.meal_id for m in meals])
        # the photo itself is not part of the share
        out.meals = [
            (await _meal_out(db, m, items.get(m.meal_id, []))).model_copy(update={"photo_url": None}) for m in meals
        ]
    elif scope == "daily_records":
        rows = await db.scalars(
            current_records(user_id)
            .where(DailyRecord.local_date >= since)
            .order_by(DailyRecord.local_date.desc(), DailyRecord.event_time.desc())
        )
        out.daily_records = await _outs(db, rows.all())
    elif scope == "medications":
        meds = await db.scalars(
            select(Medication)
            .where(Medication.user_id == user_id, Medication.replaced_by.is_(None))
            .order_by(Medication.entry_time)
        )
        out.medications = [medication_out(m, None, with_label=False) for m in meds.all()]
    else:
        name = await _name(db, user_id)
        recs = (await db.scalars(_recent([user_id]).order_by(Recommendation.created_at.desc()).limit(50))).all()
        out.recommendations = [await _shared_rec(db, me, r, name, permission.scopes) for r in recs]
    audit(db, me.user_id, f"view_{scope}", f"user:{user_id}")
    await db.commit()
    return out


@router.get("/dietitian/reviews/queue", response_model=list[SharedRecommendationOut], responses=ERRORS)
async def queue(me: Dt, db: DB) -> list[SharedRecommendationOut]:
    """Current suggestions waiting for an optional review, newest first. The person already has them."""
    shared = {
        p.user_id: (n, p.scopes)
        for p, n in await _sharing_with(db, me.dietitian_id)
        if "recommendations" in p.scopes
    }  # fmt: skip
    if not shared:
        return []
    mine_stopped = (
        (ProfessionalReview.dietitian_id == me.dietitian_id)
        & (ProfessionalReview.decision == "revise")
        & (ProfessionalReview.revision["status"].astext != "RELEASED")
    )
    recs = (
        await db.scalars(
            _recent(list(shared))
            .outerjoin(ProfessionalReview, ProfessionalReview.recommendation_id == Recommendation.recommendation_id)
            .where(Recommendation.status == "RELEASED", ProfessionalReview.review_id.is_(None) | mine_stopped)
            .order_by(Recommendation.created_at.desc())
            .limit(50)
        )
    ).all()
    out = [await _shared_rec(db, me, r, *shared[r.user_id]) for r in recs]
    for user_id in {r.user_id for r in recs}:
        audit(db, me.user_id, "view_review_queue", f"user:{user_id}")
    await db.commit()
    return out


async def _existing(db: AsyncSession, recommendation_id: uuid.UUID) -> Recommendation:
    rec = await db.get(Recommendation, recommendation_id)
    if rec is None:
        raise not_shared()  # the same answer as for one that exists but is not shared
    return rec


@router.get("/dietitian/recommendations/{recommendation_id}", response_model=SharedRecommendationOut, responses=ERRORS)
async def shared_recommendation(recommendation_id: uuid.UUID, me: Dt, db: DB) -> SharedRecommendationOut:
    rec = await _existing(db, recommendation_id)
    permission = await active_permission(db, me.dietitian_id, rec.user_id, "recommendations")
    if rec.status not in ("RELEASED", "OUTDATED") or rec.created_at < _since():
        raise not_shared()
    out = await _shared_rec(db, me, rec, await _name(db, rec.user_id), permission.scopes)
    audit(db, me.user_id, "view_recommendation", f"recommendation:{recommendation_id}")
    await db.commit()
    return out


@router.get("/dietitian/foods", response_model=list[CheckableFoodOut], responses=ERRORS)
async def checkable_foods(_: Dt, db: DB, q: Annotated[str, Query(max_length=100)] = "") -> list[CheckableFoodOut]:
    """Foods a revision can use: those with both nutrient values and an entry in the knowledge graph."""
    rows = [i for i in known_foods(await CataloguePlanner().candidates(db)).values() if i.kg_id]
    wanted = q.strip().casefold()
    hits = [i for i in rows if not wanted or any(wanted in n.casefold() or mentions(wanted, [n]) for n in i.names)]
    # a match in the shown name comes first: "chicken" also finds eggs through the graph's "chicken egg"
    hits.sort(key=lambda i: (wanted not in i.name.casefold(), i.name.casefold()))
    return [CheckableFoodOut(food_id=i.food_id, name=i.name, food_name=i.fdc_name) for i in hits]


@router.post(
    "/recommendations/{recommendation_id}/review", status_code=201, response_model=ReviewSavedOut, responses=ERRORS
)
async def review(
    recommendation_id: uuid.UUID, body: ReviewIn, me: Dt, db: DB, key: str = Depends(require_idempotency_key)
) -> ReviewSavedOut:
    """Approve, revise or reject. The original suggestion is never changed.

    Access is checked before anything else, also for a repeated request, and the permission cannot end halfway.
    """
    rec = await _existing(db, recommendation_id)
    permission = await active_permission(db, me.dietitian_id, rec.user_id, "recommendations", hold=True)

    async def work() -> ReviewSavedOut:
        result, state_id = None, None
        if body.revised_items is not None:
            original = (await _out(db, rec)).meal
            items = [RevisedItem(i.food_id, i.grams) for i in body.revised_items]
            result, state_id = await check_revision(db, rec, original.name if original else "Meal", items)
        else:
            await get_twin(db, rec.user_id, lock=True)  # a change of the record and this decision cannot cross
        await db.refresh(rec)
        if rec.status != "RELEASED":
            raise ApiError(409, "not_current", "Only a current suggestion can be reviewed. This one is outdated.")
        row = await review_of(db, recommendation_id)
        if row is not None and not may_try_again(row, me.dietitian_id):
            raise ApiError(409, "already_reviewed", "This suggestion already has a review.")
        if row is None:
            row = ProfessionalReview(
                review_id=uuid.uuid4(), recommendation_id=recommendation_id, dietitian_id=me.dietitian_id
            )
            db.add(row)
        else:
            earlier = {"reason": row.reason, "reviewed_at": row.reviewed_at.isoformat(), "revision": row.revision}
            row.attempts = [*(row.attempts or []), earlier]
        row.permission_id, row.decision, row.reason = permission.permission_id, body.decision, body.reason
        row.reviewed_at, row.revision, row.revision_state_id = datetime.now(UTC), result, state_id
        audit(db, me.user_id, f"review_{body.decision}", f"recommendation:{recommendation_id}")
        await db.flush()
        return ReviewSavedOut(
            review_id=row.review_id,
            recommendation_id=recommendation_id,
            decision=body.decision,
            revision_status=result["status"] if result else None,
        )

    return await run_once(
        db, user_id=me.user_id, endpoint=f"POST /recommendations/{recommendation_id}/review", key=key,
        payload=body.model_dump(mode="json"), model=ReviewSavedOut, work=work,
    )  # fmt: skip


# ---- The person's side ---------------------------------------------------------------------------------------------


@router.get("/recommendations/{recommendation_id}/review", response_model=ReviewOut | None, responses=ERRORS)
async def my_review(recommendation_id: uuid.UUID, me: Me, db: DB) -> ReviewOut | None:
    """The professional decision on the user's own suggestion, or null. It stays after sharing ends."""
    rec = await db.get(Recommendation, recommendation_id)
    if rec is None or rec.user_id != me.user_id:
        raise ApiError(404, "not_found", "This recommendation does not exist.")
    row = await review_of(db, recommendation_id)
    return await review_out(db, row, me.user_id) if row else None
