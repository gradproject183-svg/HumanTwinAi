"""Meals by photo (UC04, UC06, UC07, FR07, FR08, FR09, SI01, NFR02, NFR11).

1. POST /photo-meals: a draft meal and a short-lived signed upload link. The phone sends the JPEG straight to object
   storage; the photo never goes into PostgreSQL or the logs.
2. POST /photo-meals/{id}/analyze: quality checks without a model, then the worker asks the photo model (30 s).
3. GET /photo-meals/{id}: status, model identity, candidates mapped to FDC and the KG, and allergy prompts.
4. POST /photo-meals/{id}/confirm: the user's foods and grams. Only now is it a meal and does the twin change.
   A candidate that may contain one of the user's allergens needs `allergy_confirmed` (R9): a prediction never
   clears an allergy and is never silently passed.
5. DELETE /photo-meals/{id}: abandon the draft; the photo is deleted. Unconfirmed drafts lose their photo after 24 h.
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Self, cast

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.adapters import get_analyzer
from app.analyzer.base import UNCERTAINTY_NOTE
from app.analyzer.mapping import allergy_flags
from app.auth.deps import DB, Me
from app.common.errors import ApiError
from app.common.idempotency import require_idempotency_key, run_once
from app.core.config import get_settings
from app.db.models import Food, FoodItem, Meal, MealAnalysis
from app.jobs import queue
from app.kg.bridge import get_allergens, get_kg
from app.meals.allergy import CONFIRMED, ToCheck, catalogue_links, require_confirmation, typed_food, user_allergies
from app.meals.router import (
    ERRORS,
    MealIn,
    MealItemIn,
    MealSavedOut,
    _food_items,
    _meal_out,
    _resolve_items,
    refuse_duplicate,
)
from app.media.quality import MAX_BYTES, check_photo
from app.media.storage import StorageService
from app.twin.service import Source, record_change

router = APIRouter(prefix="/api/v1/photo-meals", tags=["photo meals"])
log = logging.getLogger("humantwin.photo")

MANUAL_NOTE = "You can always add the foods yourself: search each food and set the grams."
JOB_GRACE = timedelta(seconds=20)  # beyond the analysis budget before a lost job is called a timeout


# ---- shapes ---------------------------------------------------------------------------------------------------


class FoodOption(BaseModel):
    food_id: uuid.UUID
    fdc_id: str
    name: str
    match: Literal["fdc_id", "alias", "name", "similar"]
    energy_kcal_per_100g: float | None


class KgEntity(BaseModel):
    status: str | None
    id: str | None
    name: str | None


class AllergenFlag(BaseModel):
    allergen_id: str
    allergen: str
    via: str = Field(description="The predicted food or its source ingredient that maps to the allergen")


class CandidateOut(BaseModel):
    index: int
    predicted_name: str = Field(description="The model's words. A prediction until the user confirms it")
    status: Literal["predicted"] = "predicted"
    estimate_grams: float | None = Field(description="The model's rough estimate, or null. Never a measurement")
    food: FoodOption | None = Field(description="Pre-selected FDC record (alias or name match only), or null")
    match: Literal["fdc_id", "alias", "name", "similar", "none"]
    options: list[FoodOption]
    kg: KgEntity | None
    contains: list[str] = Field(description="Source ingredients the catalogue declares for the selected food")
    allergy_flags: list[AllergenFlag] = Field(description="Possible matches with the user's allergies: ask to confirm")


class AllergyNote(BaseModel):
    status: Literal["please_confirm", "not_cleared", "allergies_unknown", "no_allergies", "kg_unavailable"]
    message: str


class AnalysisOut(BaseModel):
    analysis_id: uuid.UUID
    status: Literal["queued", "running", "done", "unresolved"]
    reason: str | None
    message: str | None
    analyzer: str | None
    model_id: str | None
    model_version: str | None
    prompt_version: str | None
    dish: str | None = None  # the model's dish name: a prediction, shown as "looks like"
    latency_ms: int | None
    created_at: datetime
    finished_at: datetime | None
    uncertainty_note: str = UNCERTAINTY_NOTE
    candidates: list[CandidateOut]
    allergy: AllergyNote | None


class AnalyzerInfo(BaseModel):
    analyzer: str
    model_id: str | None
    ready: bool
    message: str


class PhotoDraftOut(BaseModel):
    draft_id: uuid.UUID
    status: Literal["awaiting_upload", "analysing", "ready", "unresolved", "confirmed", "abandoned"]
    upload_url: str | None = Field(description="Signed PUT link (Content-Type image/jpeg) while no analysis has run")
    upload_expires_in: int | None
    photo_url: str | None = Field(description="Short-lived signed GET link to the photo")
    analysis: AnalysisOut | None
    manual_entry_note: str = MANUAL_NOTE
    meal_id: uuid.UUID | None = Field(None, description="Set once confirmed: the saved meal")


class CandidateDecision(BaseModel):
    index: int = Field(ge=0)
    decision: Literal["accepted", "rejected"]


class PhotoItemIn(MealItemIn):
    candidate_index: int | None = Field(None, ge=0, description="The candidate this item confirms, if any")


class PhotoConfirmIn(MealIn):
    items: list[PhotoItemIn] = Field(min_length=1, max_length=30)  # type: ignore[assignment]
    decisions: list[CandidateDecision] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        rejected = {d.index for d in self.decisions if d.decision == "rejected"}
        if any(i.candidate_index in rejected for i in self.items if i.candidate_index is not None):
            raise ValueError("A rejected candidate cannot also be an item.")
        return self


# ---- helpers --------------------------------------------------------------------------------------------------


async def _draft(db: AsyncSession, user_id: uuid.UUID, draft_id: uuid.UUID) -> Meal:
    meal = await db.scalar(
        select(Meal).where(Meal.meal_id == draft_id, Meal.user_id == user_id, Meal.source == "photo")
    )
    if meal is None:
        raise ApiError(404, "not_found", "No photo meal with this ID.")
    return meal


async def _latest(db: AsyncSession, meal_id: uuid.UUID) -> MealAnalysis | None:
    a: MealAnalysis | None = await db.scalar(
        select(MealAnalysis).where(MealAnalysis.meal_id == meal_id).order_by(MealAnalysis.created_at.desc()).limit(1)
    )
    return a


def _photo_items(
    resolved: list[tuple[MealItemIn, Food, Decimal, str]],
) -> list[tuple[PhotoItemIn, Food, Decimal, str]]:
    return cast(list[tuple[PhotoItemIn, Food, Decimal, str]], resolved)


def _kept(candidate: dict[str, Any], food: Food | None, links: dict[str, dict[str, str]]) -> ToCheck:
    """A kept prediction: its own words and ingredients, plus those of the FDC record the user chose."""
    known = dict(zip(candidate.get("contains_kg", []), candidate.get("contains", []), strict=False))
    record = typed_food(food, links) if food else ToCheck("")
    known |= dict(zip(record.contains_kg, record.contains, strict=True))
    name = candidate["predicted_name"]
    return ToCheck(name, list(known), list(known.values()), f"{name}, {record.words}")


async def _expire_lost_job(db: AsyncSession, a: MealAnalysis) -> None:
    """A job the worker lost or killed ends UNRESOLVED (timeout), never as a result (NFR02)."""
    if a.status not in ("queued", "running"):
        return
    budget = timedelta(seconds=get_settings().analysis_timeout_s) + JOB_GRACE
    live = await asyncio.to_thread(queue.fetch, str(a.analysis_id))
    lost = live is None or live[0] in ("failed", "timeout")
    if lost and datetime.now(UTC) - a.created_at > (JOB_GRACE if live is not None else budget):
        a.status, a.reason = "unresolved", "timeout"
        a.message = f"The photo model did not finish within {get_settings().analysis_timeout_s} seconds."
        a.finished_at = datetime.now(UTC)
        await db.commit()


async def _analysis_out(db: AsyncSession, user_id: uuid.UUID, a: MealAnalysis) -> AnalysisOut:
    candidates = a.candidates or []
    allergy: AllergyNote | None = None
    flags: dict[int, list[dict[str, Any]]] = {}
    if a.status == "done" and candidates:
        declared, groups, allergens = await user_allergies(db, user_id)
        kg = get_kg()
        if declared == "unknown":
            allergy = AllergyNote(
                status="allergies_unknown",
                message="Your allergies are not recorded, so these foods cannot be checked against them.",
            )
        elif not allergens:
            allergy = AllergyNote(status="no_allergies", message="You recorded that you have no allergies.")
        elif not kg.ok:
            allergy = AllergyNote(
                status="kg_unavailable", message="Allergy matching is unavailable right now. Check each food yourself."
            )
        else:
            flags = await asyncio.to_thread(allergy_flags, kg, candidates, groups)
            names = get_allergens().groups
            if flags:
                found = sorted({names.get(f["allergen_id"], f["allergen"]) for fs in flags.values() for f in fs})
                allergy = AllergyNote(
                    status="please_confirm",
                    message=f"Some predicted foods may contain {', '.join(found)}, which you are allergic to. "
                    "Please confirm what is really in your meal.",
                )
            else:
                allergy = AllergyNote(
                    status="not_cleared",
                    message=f"These foods could not be checked for {', '.join(allergens)}. The allergen list covers "
                    "raw foods, not what is made from them (pasta, cheese, sauces). Check each food yourself.",
                )
    return AnalysisOut(
        analysis_id=a.analysis_id,
        status=a.status,
        reason=a.reason,
        message=a.message,
        analyzer=a.analyzer,
        model_id=a.model_id,
        model_version=a.model_version,
        prompt_version=a.prompt_version,
        dish=a.dish,
        latency_ms=a.latency_ms,
        created_at=a.created_at,
        finished_at=a.finished_at,
        candidates=[
            CandidateOut(**{k: v for k, v in c.items() if k != "contains_kg"}, allergy_flags=flags.get(c["index"], []))
            for c in candidates
        ],
        allergy=allergy,
    )


def _status(meal: Meal, a: MealAnalysis | None) -> str:
    if meal.confirmation_status == "confirmed":
        return "confirmed"
    if meal.deleted_at is not None:
        return "abandoned"
    if a is None:
        return "awaiting_upload"
    return {"queued": "analysing", "running": "analysing", "done": "ready", "unresolved": "unresolved"}[a.status]


async def _draft_out(db: AsyncSession, user_id: uuid.UUID, meal: Meal) -> PhotoDraftOut:
    a = await _latest(db, meal.meal_id)
    if a is not None:
        await _expire_lost_job(db, a)
    status = _status(meal, a)
    storage = StorageService()
    uploading = status in ("awaiting_upload", "unresolved") and meal.photo_key is not None
    return PhotoDraftOut(
        draft_id=meal.meal_id,
        status=status,
        upload_url=storage.upload_url(meal.photo_key) if uploading and meal.photo_key else None,
        upload_expires_in=get_settings().signed_url_seconds if uploading else None,
        photo_url=storage.download_url(meal.photo_key) if meal.photo_key else None,
        analysis=await _analysis_out(db, user_id, a) if a else None,
        meal_id=meal.meal_id if status == "confirmed" else None,
    )


# ---- endpoints ------------------------------------------------------------------------------------------------


@router.get("/analyzer", response_model=AnalyzerInfo, responses=ERRORS)
async def analyzer_info(me: Me) -> AnalyzerInfo:
    """Which photo model is configured and whether it can be reached (no photo is sent)."""
    a = get_analyzer()
    if a is None:
        return AnalyzerInfo(analyzer="none", model_id=None, ready=False, message="Photo analysis is switched off.")
    ready, message = await asyncio.to_thread(a.ready)
    return AnalyzerInfo(analyzer=a.name, model_id=a.model_id, ready=ready, message=message)


@router.post("", status_code=201, response_model=PhotoDraftOut, responses=ERRORS)
async def create_draft(me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> PhotoDraftOut:
    """Start a photo meal: a draft and a signed upload link (5 minutes). Upload the JPEG with PUT, then analyze."""

    async def work() -> PhotoDraftOut:
        meal = Meal(
            meal_id=uuid.uuid4(),
            user_id=me.user_id,
            meal_time=datetime.now(UTC),
            entry_time=datetime.now(UTC),
            source="photo",
            confirmation_status="draft",
            photo_key=StorageService.new_key(),
            client_request_id=key,
        )
        db.add(meal)
        await db.flush()
        try:  # the photo of a draft that is never confirmed is deleted after DRAFT_PHOTO_HOURS
            await asyncio.to_thread(
                lambda: queue.get_queue().enqueue_in(
                    timedelta(hours=get_settings().draft_photo_hours),
                    "app.analyzer.job.cleanup_draft",
                    str(meal.meal_id),
                )  # fmt: skip
            )
        except Exception:
            log.warning("cleanup not scheduled; the sweep will catch it", extra={"meal_id": str(meal.meal_id)})
        return await _draft_out(db, me.user_id, meal)

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /photo-meals", key=key, payload={}, model=PhotoDraftOut, work=work
    )


@router.get("/{draft_id}", response_model=PhotoDraftOut, responses=ERRORS)
async def get_draft(draft_id: uuid.UUID, me: Me, db: DB) -> PhotoDraftOut:
    """Poll this while the status is "analysing". Candidates are predictions until confirmed."""
    return await _draft_out(db, me.user_id, await _draft(db, me.user_id, draft_id))


@router.post("/{draft_id}/analyze", status_code=202, response_model=PhotoDraftOut, responses=ERRORS)
async def analyze(draft_id: uuid.UUID, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> PhotoDraftOut:
    """Check the uploaded photo (no model) and, if usable, queue the analysis. An unusable photo or a switched-off
    model ends UNRESOLVED with a clear reason, and manual entry is always offered."""

    async def work() -> PhotoDraftOut:
        meal = await _draft(db, me.user_id, draft_id)
        if meal.confirmation_status != "draft" or meal.deleted_at is not None or not meal.photo_key:
            raise ApiError(409, "not_a_draft", "This photo meal is already confirmed or abandoned.")
        prior = await _latest(db, meal.meal_id)
        if prior is not None and prior.status in ("queued", "running"):
            return await _draft_out(db, me.user_id, meal)
        storage = StorageService()
        size = await asyncio.to_thread(storage.size, meal.photo_key)
        if size is None:
            raise ApiError(409, "photo_missing", "The photo has not been uploaded yet. Upload it, then try again.")
        a = MealAnalysis(analysis_id=uuid.uuid4(), meal_id=meal.meal_id, user_id=me.user_id, status="queued")
        if size > MAX_BYTES:
            quality = check_photo(b"\0" * (MAX_BYTES + 1))
        else:
            quality = check_photo(await asyncio.to_thread(storage.get_bytes, meal.photo_key))
        a.quality = {k: v for k, v in quality.__dict__.items() if k != "message"}
        analyzer = get_analyzer()
        if not quality.ok:
            a.status, a.reason, a.message = "unresolved", quality.code, quality.message
        elif analyzer is None:
            a.status, a.reason, a.message = "unresolved", "not_configured", "Photo analysis is switched off."
        if a.status == "unresolved":
            a.candidates, a.finished_at = [], datetime.now(UTC)
        db.add(a)
        await db.flush()
        if a.status == "queued":
            await db.commit()  # the worker must see the row
            try:
                await asyncio.to_thread(
                    queue.enqueue,
                    "app.analyzer.job.run_analysis",
                    str(a.analysis_id),
                    get_settings().analysis_timeout_s + 15,
                    analysis_id=str(a.analysis_id),
                )
            except Exception:
                log.exception("enqueue failed")
                a.status, a.reason = "unresolved", "unavailable"
                a.message, a.candidates, a.finished_at = "The analysis queue is not reachable.", [], datetime.now(UTC)
            await db.refresh(a)
        return await _draft_out(db, me.user_id, meal)

    return await run_once(
        db, user_id=me.user_id, endpoint=f"POST /photo-meals/{draft_id}/analyze", key=key, payload={},
        model=PhotoDraftOut, work=work,
    )  # fmt: skip


@router.post("/{draft_id}/confirm", response_model=MealSavedOut, responses=ERRORS)
async def confirm(
    draft_id: uuid.UUID, body: PhotoConfirmIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)
) -> MealSavedOut:
    """Save the foods and grams the user confirmed. Only now does the meal count and the twin get a new version.
    Rejected candidates are excluded. If the user has any allergy on file, the request must carry
    `allergy_confirmed: true`; otherwise it is refused (409 allergy_confirmation_needed) with the question to ask:
    which foods may contain an allergen, and which could not be checked.
    """

    async def work() -> MealSavedOut:
        meal = await _draft(db, me.user_id, draft_id)
        if meal.confirmation_status != "draft" or meal.deleted_at is not None:
            raise ApiError(409, "not_a_draft", "This photo meal is already confirmed or abandoned.")
        a = await _latest(db, meal.meal_id)
        candidates = (a.candidates or []) if a else []
        indexes = {c["index"] for c in candidates}
        linked = {i.candidate_index for i in body.items if i.candidate_index is not None}
        if not linked <= indexes or not {d.index for d in body.decisions} <= indexes:
            raise ApiError(422, "unknown_candidate", "An item refers to a candidate that this analysis did not list.")
        accepted = linked | {d.index for d in body.decisions if d.decision == "accepted"}
        resolved = await _resolve_items(db, body)
        # Asked whenever the user has an allergy, not only on a match: the graph never clears a food
        # (UNABLE_TO_CLEAR_ALLERGEN_RISK). Kept predictions are checked with the record the user chose, and foods
        # added by hand like typed ones.
        links = await catalogue_links(db)
        by_index = {c["index"]: c for c in candidates}
        chosen = {i.candidate_index: f for i, f, _, _ in _photo_items(resolved) if i.candidate_index is not None}
        foods = [_kept(by_index[n], chosen.get(n), links) for n in sorted(accepted)]
        by_hand = {f.food_id: f for i, f, _, _ in _photo_items(resolved) if i.candidate_index is None}
        foods += [typed_food(f, links) for f in by_hand.values()]
        asked = await require_confirmation(db, me.user_id, foods, body.allergy_confirmed)
        if not body.confirm_new:
            await refuse_duplicate(db, me.user_id, body.meal_time, {i.food_id for i in body.items})
        meal.meal_time, meal.local_date, meal.meal_type = body.meal_time, body.meal_time.date(), body.meal_type
        meal.entry_time, meal.confirmation_status = datetime.now(UTC), "confirmed"
        food_items: list[FoodItem] = _food_items(meal, resolved)
        estimates = {c["index"]: c.get("estimate_grams") for c in candidates}
        for fi, item in zip(food_items, body.items, strict=True):
            if item.candidate_index is not None and estimates.get(item.candidate_index) is not None:
                fi.estimated_grams = estimates[item.candidate_index]
        db.add_all(food_items)
        if a is not None:
            a.decisions = {
                "decisions": [d.model_dump() for d in body.decisions],
                "items": [{"candidate_index": i.candidate_index, "food_id": str(i.food_id)} for i in body.items],
                "allergy_confirmed": body.allergy_confirmed,
                "confirmed_at": datetime.now(UTC).isoformat(),
            }
        reason = "Meal added from photo" + (f" ({CONFIRMED})" if asked else "")
        state = await record_change(db, me.user_id, reason, [Source("meal", meal.meal_id)], force=True)
        return MealSavedOut(twin_version=state.version if state else None, meal=await _meal_out(db, meal, food_items))

    return await run_once(
        db, user_id=me.user_id, endpoint=f"POST /photo-meals/{draft_id}/confirm", key=key,
        payload=body.model_dump(mode="json"), model=MealSavedOut, work=work,
    )  # fmt: skip


@router.delete("/{draft_id}", response_model=PhotoDraftOut, responses=ERRORS)
async def abandon(draft_id: uuid.UUID, me: Me, db: DB) -> PhotoDraftOut:
    """Abandon a draft: its photo is deleted now. A confirmed meal is deleted from the meal screen instead."""
    meal = await _draft(db, me.user_id, draft_id)
    if meal.confirmation_status == "confirmed":
        raise ApiError(409, "already_confirmed", "This meal is saved. Delete it from the meal screen.")
    if meal.deleted_at is None:
        if meal.photo_key:
            await asyncio.to_thread(StorageService().delete, meal.photo_key)
        meal.photo_key, meal.deleted_at = None, datetime.now(UTC)
        await db.commit()
    return await _draft_out(db, me.user_id, meal)
