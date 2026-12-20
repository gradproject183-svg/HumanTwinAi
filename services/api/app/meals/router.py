"""Meals by hand (UC05, UC08, FR05, FR06, FR10, FR11, FR17, NFR05, NFR06).

The user picks FDC foods and grams (or an FDC household portion), previews the nutrients, then confirms. Only a
confirmed meal counts and only then does the twin get a new version. A correction creates a new meal record and the
old one points to it (`replaced_by`); a deletion marks the record (`deleted_at`) and keeps it. Nothing is overwritten.
Nutrients are calculated from FDC values each time they are shown; unknown values stay unknown (never zero).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.db.models import Food, FoodItem, FoodPortion, Meal, User
from app.meals.allergy import CONFIRMED, catalogue_links, require_confirmation, typed_food
from app.media.storage import StorageService
from app.nutrition.calculator import Item, summary
from app.nutrition.intake import calc_items, current_meals, day_totals, items_by_meal
from app.nutrition.nutrients import CORE
from app.nutrition.schemas import TotalsOut
from app.nutrition.service import fdc_url, foods_by_id, per_100g
from app.twin.service import Source, record_change

router = APIRouter(prefix="/api/v1", tags=["meals"])
ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorBody},
    401: {"model": ErrorBody},
    404: {"model": ErrorBody},
    409: {"model": ErrorBody},
    422: {"model": ErrorBody},
}

MealType = Literal["breakfast", "lunch", "dinner", "snack"]
MAX_RANGE_DAYS = 92
CLOCK_SKEW = timedelta(minutes=10)
SAME_TIME = timedelta(minutes=30)  # two entries of one meal, for example by photo and by hand


# ---- shapes ---------------------------------------------------------------------------------------------------


class MealItemIn(BaseModel):
    food_id: uuid.UUID
    grams: Decimal | None = Field(None, gt=0, le=5000, decimal_places=1, description="Grams eaten")
    portion_id: uuid.UUID | None = Field(None, description="An FDC household portion of this food")
    quantity: Decimal | None = Field(None, gt=0, le=100, decimal_places=2, description="How many of the portion")

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        by_portion = self.portion_id is not None or self.quantity is not None
        if self.grams is None and not by_portion:
            raise ValueError("Give the grams, or a portion and how many.")
        if self.grams is not None and by_portion:
            raise ValueError("Give either grams or a portion, not both.")
        if by_portion and (self.portion_id is None or self.quantity is None):
            raise ValueError("A portion needs both portion_id and quantity.")
        return self


class MealItemsIn(BaseModel):
    items: list[MealItemIn] = Field(min_length=1, max_length=30)


class MealIn(MealItemsIn):
    meal_time: AwareDatetime = Field(description="When it was eaten, with the time-zone offset of the phone")
    meal_type: MealType | None = None
    allergy_confirmed: bool = Field(
        False, description="The user has seen the allergy question for these foods and confirms them anyway"
    )
    confirm_new: bool = Field(
        False, description="The user was told the same meal is already logged around this time and says it is another"
    )

    @model_validator(mode="after")
    def _not_future(self) -> Self:
        if self.meal_time > datetime.now(UTC) + CLOCK_SKEW:
            raise ValueError("The meal time is in the future.")
        return self


class MealItemOut(BaseModel):
    food_item_id: uuid.UUID | None
    food_id: uuid.UUID
    fdc_id: str
    name: str
    grams: float
    quantity: float | None
    unit: str | None = Field(description="'g' or the household portion used")
    source_url: str
    nutrients: TotalsOut


class MealOut(BaseModel):
    meal_id: uuid.UUID
    meal_time: datetime
    local_date: date | None
    meal_type: MealType | None
    source: str
    status: Literal["current", "replaced", "deleted"]
    replaced_by: uuid.UUID | None
    entry_time: datetime
    items: list[MealItemOut]
    totals: TotalsOut
    photo_url: str | None = Field(None, description="Short-lived signed link to the meal photo (photo meals only)")


class MealVersionOut(BaseModel):
    meal_id: uuid.UUID
    entry_time: datetime
    status: Literal["current", "replaced", "deleted"]
    foods: list[str]
    energy_kcal: float | None
    energy_complete: bool


class MealDetailOut(MealOut):
    history: list[MealVersionOut] = Field(description="This meal's records, newest first (corrections keep history)")


class MealSavedOut(BaseModel):
    twin_version: int | None = Field(description="New twin version, or null when nothing changed")
    meal: MealOut


class MealDeletedOut(BaseModel):
    twin_version: int | None
    meal_id: uuid.UUID


class PreviewOut(BaseModel):
    items: list[MealItemOut]
    totals: TotalsOut


class DayOut(BaseModel):
    date: date
    meals: int
    totals: TotalsOut


class PeriodOut(BaseModel):
    start: date
    end: date
    days: list[DayOut] = Field(description="Days that have meals, newest first")
    totals: TotalsOut = Field(description="All meals in the period")


# ---- helpers --------------------------------------------------------------------------------------------------


def _totals(items: list[Item]) -> TotalsOut:
    return TotalsOut.model_validate(summary(items, CORE))


async def _resolve_items(db: AsyncSession, body: MealItemsIn) -> list[tuple[MealItemIn, Food, Decimal, str]]:
    """Check the foods and portions exist and turn every item into grams."""
    foods = await foods_by_id(db, [i.food_id for i in body.items])
    portion_ids = [i.portion_id for i in body.items if i.portion_id]
    portions = (
        {
            p.portion_id: p
            for p in (await db.scalars(select(FoodPortion).where(FoodPortion.portion_id.in_(portion_ids))))
        }
        if portion_ids
        else {}
    )
    out = []
    for n, item in enumerate(body.items):
        food = foods.get(item.food_id)
        if food is None:
            raise ApiError(422, "unknown_food", "This food is not in FoodData Central. Search again.", f"items.{n}")
        if item.portion_id is not None:
            portion = portions.get(item.portion_id)
            if portion is None or portion.food_id != food.food_id:
                raise ApiError(422, "unknown_portion", "This portion does not belong to this food.", f"items.{n}")
            assert item.quantity is not None
            # quantity counts the portion as labelled: 1 x "2 slices" is the FDC gram weight of 2 slices
            grams = (item.quantity * portion.gram_weight).quantize(Decimal("0.1"))
            if grams <= 0 or grams > 5000:
                raise ApiError(422, "validation_error", "The portion works out at more than 5 kg.", f"items.{n}")
            out.append((item, food, grams, portion.label))
        else:
            assert item.grams is not None
            out.append((item, food, item.grams, "g"))
    return out


Row = tuple[FoodItem | None, Food, Decimal, Decimal | None, str | None]  # item, food, grams, quantity, unit


async def _item_outs(db: AsyncSession, rows: Sequence[Row]) -> tuple[list[MealItemOut], list[Item]]:
    values = await per_100g(db, [f.food_id for _, f, _, _, _ in rows])
    outs: list[MealItemOut] = []
    calc: list[Item] = []
    for fi, food, grams, quantity, unit in rows:
        item = Item(food.food_name, grams, values.get(food.food_id, {}))
        calc.append(item)
        outs.append(
            MealItemOut(
                food_item_id=fi.food_item_id if fi else None,
                food_id=food.food_id,
                fdc_id=food.source_id,
                name=food.food_name,
                grams=float(grams),
                quantity=None if quantity is None else float(quantity),
                unit=unit,
                source_url=fdc_url(food.source_id),
                nutrients=_totals([item]),
            )
        )
    return outs, calc


def _status(meal: Meal) -> Literal["current", "replaced", "deleted"]:
    if meal.deleted_at is not None:
        return "deleted"
    return "replaced" if meal.replaced_by is not None else "current"


async def _meal_out(db: AsyncSession, meal: Meal, food_items: list[FoodItem] | None = None) -> MealOut:
    if food_items is None:
        food_items = (await items_by_meal(db, [meal.meal_id])).get(meal.meal_id, [])
    foods = await foods_by_id(db, [fi.food_id for fi in food_items if fi.food_id])
    rows = [
        (fi, foods[fi.food_id], fi.confirmed_grams or Decimal(0), fi.quantity, fi.unit)
        for fi in food_items
        if fi.food_id in foods
    ]
    items, calc = await _item_outs(db, rows)
    return MealOut(
        meal_id=meal.meal_id,
        meal_time=meal.meal_time,
        local_date=meal.local_date,
        meal_type=meal.meal_type,
        source=meal.source,
        status=_status(meal),
        replaced_by=meal.replaced_by,
        entry_time=meal.entry_time,
        items=items,
        totals=_totals(calc),
        photo_url=StorageService().download_url(meal.photo_key) if meal.photo_key else None,
    )


def _new_meal(user_id: uuid.UUID, body: MealIn, key: str) -> Meal:
    return Meal(
        meal_id=uuid.uuid4(),
        user_id=user_id,
        meal_time=body.meal_time,
        local_date=body.meal_time.date(),  # the day as the phone saw it (its own offset)
        entry_time=datetime.now(UTC),
        source="manual",
        confirmation_status="confirmed",
        client_request_id=key,
        meal_type=body.meal_type,
    )


def _food_items(meal: Meal, resolved: list[tuple[MealItemIn, Food, Decimal, str]]) -> list[FoodItem]:
    return [
        FoodItem(
            food_item_id=uuid.uuid4(),
            meal_id=meal.meal_id,
            food_id=food.food_id,
            quantity=item.quantity if item.portion_id else grams,
            unit=unit,
            confirmed_grams=grams,
            confirmation_status="confirmed",
            seq=seq,
        )
        for seq, (item, food, grams, unit) in enumerate(resolved)
    ]


async def _allergy_check(db: AsyncSession, user_id: uuid.UUID, body: MealIn, foods: Sequence[Food]) -> str:
    """Ask the allergy question for these foods (409) unless it was answered. Returns the note for the twin reason."""
    distinct = list({f.food_id: f for f in foods}.values())
    links = await catalogue_links(db) if distinct else {}
    asked = await require_confirmation(db, user_id, [typed_food(f, links) for f in distinct], body.allergy_confirmed)
    return f" ({CONFIRMED})" if asked else ""


async def refuse_duplicate(db: AsyncSession, user_id: uuid.UUID, at: datetime, food_ids: set[uuid.UUID]) -> None:
    """The same foods already logged around this time: ask before counting them twice (alternative flow "Detect
    Duplicate Meal"). Grams may differ, since the same plate is often entered once by photo and once by hand."""
    await db.execute(select(User.user_id).where(User.user_id == user_id).with_for_update())  # one writer per user
    near = (
        await db.scalars(
            current_meals(user_id).where(Meal.meal_time >= at - SAME_TIME, Meal.meal_time <= at + SAME_TIME)
        )
    ).all()
    by_meal = await items_by_meal(db, [m.meal_id for m in near])
    if any({fi.food_id for fi in by_meal.get(m.meal_id, [])} == food_ids for m in near):
        raise ApiError(
            409, "duplicate_meal", "The same foods are already in your log around this time. Is this another meal?"
        )  # fmt: skip


async def _mine(db: AsyncSession, user_id: uuid.UUID, meal_id: uuid.UUID) -> Meal:
    meal = await db.scalar(
        select(Meal).where(
            Meal.meal_id == meal_id, Meal.user_id == user_id, Meal.confirmation_status == "confirmed"
        )  # a photo draft is not a meal until confirmed (FR08)
    )
    if meal is None:
        raise ApiError(404, "not_found", "No meal with this ID.")
    return meal


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=6)
    if start > end:
        raise ApiError(422, "validation_error", "The start date must not be after the end date.", "start")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise ApiError(422, "validation_error", f"Choose at most {MAX_RANGE_DAYS} days.", "start")
    return start, end


# ---- endpoints ------------------------------------------------------------------------------------------------


@router.post("/meals/preview", response_model=PreviewOut, responses=ERRORS)
async def preview_meal(body: MealItemsIn, me: Me, db: DB) -> PreviewOut:
    """Nutrients for foods and grams before confirming. Saves nothing and changes no twin version."""
    resolved = await _resolve_items(db, body)
    items, calc = await _item_outs(
        db,
        [
            (None, food, grams, item.quantity if item.portion_id else grams, unit)
            for item, food, grams, unit in resolved
        ],
    )
    return PreviewOut(items=items, totals=_totals(calc))


@router.post("/meals", status_code=201, response_model=MealSavedOut, responses=ERRORS)
async def add_meal(body: MealIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> MealSavedOut:
    """Confirm a meal entered by hand. The twin gets a new version. A retry with the same key creates nothing.
    Two questions may come first, and nothing is saved until they are answered: 409 allergy_confirmation_needed when
    the user has any allergy on file (answer: `allergy_confirmed: true`), then 409 duplicate_meal when the same foods
    are already logged around this time (answer: `confirm_new: true`)."""

    async def work() -> MealSavedOut:
        resolved = await _resolve_items(db, body)
        note = await _allergy_check(db, me.user_id, body, [food for _, food, _, _ in resolved])
        if not body.confirm_new:
            await refuse_duplicate(db, me.user_id, body.meal_time, {i.food_id for i in body.items})
        meal = _new_meal(me.user_id, body, key)
        db.add(meal)
        await db.flush()
        food_items = _food_items(meal, resolved)
        db.add_all(food_items)
        state = await record_change(db, me.user_id, f"Meal added{note}", [Source("meal", meal.meal_id)], force=True)
        return MealSavedOut(twin_version=state.version if state else None, meal=await _meal_out(db, meal, food_items))

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /meals", key=key,
        payload=body.model_dump(mode="json"), model=MealSavedOut, work=work,
    )  # fmt: skip


@router.get("/meals", response_model=list[MealOut], responses=ERRORS)
async def list_meals(
    me: Me, db: DB, start: Annotated[date | None, Query()] = None, end: Annotated[date | None, Query()] = None
) -> list[MealOut]:
    """Current meals between two local dates (default: the last 7 days), newest first."""
    start, end = _range(start, end)
    meals = (
        await db.scalars(
            current_meals(me.user_id)
            .where(Meal.local_date >= start, Meal.local_date <= end)
            .order_by(Meal.meal_time.desc())
        )
    ).all()
    by_meal = await items_by_meal(db, [m.meal_id for m in meals])
    return [await _meal_out(db, m, by_meal.get(m.meal_id, [])) for m in meals]


@router.get("/meals/{meal_id}", response_model=MealDetailOut, responses=ERRORS)
async def get_meal(meal_id: uuid.UUID, me: Me, db: DB) -> MealDetailOut:
    """One meal record with its history: the records it replaced and the one that replaced it."""
    meal = await _mine(db, me.user_id, meal_id)
    chain: list[Meal] = []
    newest = meal
    while newest.replaced_by is not None:  # forward to the newest correction
        nxt = await _mine(db, me.user_id, newest.replaced_by)
        newest = nxt
    cursor: Meal | None = newest
    while cursor is not None:  # back through the corrections
        chain.append(cursor)
        cursor = await db.scalar(select(Meal).where(Meal.user_id == me.user_id, Meal.replaced_by == cursor.meal_id))
    by_meal = await items_by_meal(db, [m.meal_id for m in chain])
    history = []
    for m in chain:
        items = by_meal.get(m.meal_id, [])
        calc = await calc_items(db, items)
        energy = summary(calc, ("energy_kcal",))["nutrients"][0]  # type: ignore[index]
        history.append(
            MealVersionOut(
                meal_id=m.meal_id,
                entry_time=m.entry_time,
                status=_status(m),
                foods=[f"{c.label} ({format(c.grams.normalize(), 'f')} g)" for c in calc],
                energy_kcal=energy["value"],
                energy_complete=energy["complete"],
            )
        )
    out = await _meal_out(db, meal, by_meal.get(meal.meal_id))
    return MealDetailOut(**out.model_dump(), history=history)


@router.put("/meals/{meal_id}", response_model=MealSavedOut, responses=ERRORS)
async def correct_meal(
    meal_id: uuid.UUID, body: MealIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)
) -> MealSavedOut:
    """Correct a meal (foods, grams, time). A new record replaces the old one, which is kept; totals are
    recalculated once and the twin gets a new version. A retry with the same key changes nothing. Foods that were not
    in the meal before need the allergy question answered, as when adding a meal (409 allergy_confirmation_needed)."""

    async def work() -> MealSavedOut:
        old = await _mine(db, me.user_id, meal_id)
        if old.deleted_at is not None:
            raise ApiError(409, "meal_deleted", "This meal was deleted.")
        if old.replaced_by is not None:
            raise ApiError(409, "already_replaced", "This meal was already corrected. Edit the newest one.")
        resolved = await _resolve_items(db, body)
        before = {fi.food_id for fi in (await items_by_meal(db, [old.meal_id])).get(old.meal_id, [])}
        note = await _allergy_check(
            db, me.user_id, body, [food for _, food, _, _ in resolved if food.food_id not in before]
        )
        new = _new_meal(me.user_id, body, key)
        new.source, new.photo_key = old.source, old.photo_key  # a corrected photo meal keeps its photo
        db.add(new)
        await db.flush()
        food_items = _food_items(new, resolved)
        db.add_all(food_items)
        old.replaced_by = new.meal_id
        state = await record_change(
            db,
            me.user_id,
            f"Meal corrected{note}",
            [Source("meal", old.meal_id), Source("meal", new.meal_id)],
            force=True,
        )
        return MealSavedOut(twin_version=state.version if state else None, meal=await _meal_out(db, new, food_items))

    return await run_once(
        db, user_id=me.user_id, endpoint=f"PUT /meals/{meal_id}", key=key,
        payload=body.model_dump(mode="json"), model=MealSavedOut, work=work,
    )  # fmt: skip


@router.delete("/meals/{meal_id}", response_model=MealDeletedOut, responses=ERRORS)
async def delete_meal(meal_id: uuid.UUID, me: Me, db: DB) -> MealDeletedOut:
    """Delete a meal. The record is kept (marked deleted) and the twin gets a new version. Deleting again changes
    nothing."""
    meal = await _mine(db, me.user_id, meal_id)
    if meal.replaced_by is not None:
        raise ApiError(409, "already_replaced", "This meal was corrected. Delete the newest version.")
    if meal.deleted_at is not None:
        return MealDeletedOut(twin_version=None, meal_id=meal.meal_id)
    meal.deleted_at = datetime.now(UTC)
    state = await record_change(db, me.user_id, "Meal deleted", [Source("meal", meal.meal_id)], force=True)
    await db.commit()
    return MealDeletedOut(twin_version=state.version if state else None, meal_id=meal.meal_id)


@router.get("/nutrition/days", response_model=PeriodOut, responses=ERRORS)
async def nutrition_days(
    me: Me, db: DB, start: Annotated[date | None, Query()] = None, end: Annotated[date | None, Query()] = None
) -> PeriodOut:
    """Totals per day (the phone's local date) and for the whole period. Incomplete totals are marked."""
    start, end = _range(start, end)
    meals = (await db.scalars(current_meals(me.user_id).where(Meal.local_date >= start, Meal.local_date <= end))).all()
    per_day = await day_totals(db, meals)
    days = [
        DayOut(date=d, meals=count, totals=_totals(items))
        for d, (count, items) in sorted(per_day.items(), reverse=True)
    ]
    all_items = [i for _, items in per_day.values() for i in items]
    return PeriodOut(start=start, end=end, days=days, totals=_totals(all_items))
