"""Twin Lab (FR18, FR19, UC20, UI04): ask "what if", read the answer, save the comparison.

Saving keeps a copy of both meals. It never changes a logged meal, the twin or a recommendation.
"""

import asyncio
import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal, Self

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.core.config import get_settings
from app.db.models import CatalogueMeal, DailyRecord, MealComparison, SimulationRun, SimulationScenario
from app.jobs import queue
from app.nutrition.schemas import NutrientOut
from app.recommend.router import CheckOut, CitedSourceOut, SuggestedItemOut, _day, _rule_text
from app.simulation.cards import card
from app.simulation.service import own_meal, versions
from app.simulation.weight_effect import HORIZON_DAYS, against_measurements
from app.twin.service import get_twin, latest_state

log = logging.getLogger("humantwin.simulation")
router = APIRouter(prefix="/api/v1/simulations", tags=["simulations"])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (400, 401, 404, 409, 422)}

Weeks = Literal[4, 8, 12]


class MealChoice(BaseModel):
    kind: Literal["logged", "catalogue"]
    id: uuid.UUID


class SimulateIn(BaseModel):
    a: MealChoice = Field(description="The meal as it is: one you logged, or one from the catalogue")
    b: MealChoice = Field(description="The meal to try instead")
    times_per_week: int = Field(default=5, ge=1, le=7)
    weeks: Weeks = 12
    local_time: AwareDatetime

    @model_validator(mode="after")
    def _different(self) -> Self:
        if self.a == self.b:
            raise ValueError("Choose two different meals.")
        return self


class ReasonOut(BaseModel):
    code: str
    text: str
    fix: Literal["about", "conditions"] | None = Field(description="Profile section where the answer goes")


class ModelOut(BaseModel):
    model_id: str
    model_version: str
    name: str
    what: str
    population: str
    references: list[CitedSourceOut]
    uncertainty: str
    assumptions: list[str] = Field(description="What this run assumed, with the values it used")


class SimMealOut(BaseModel):
    kind: Literal["logged", "catalogue"]
    id: uuid.UUID
    name: str
    name_ar: str | None
    reviewed: bool
    items: list[SuggestedItemOut]
    energy: NutrientOut
    outcome: Literal["checks_passed", "not_cleared", "blocked", "not_checked"]
    rule_broken: str | None
    checks: list[CheckOut]


class SideOut(BaseModel):
    value: float | None
    complete: bool
    status: Literal["below", "within", "above", "unknown"]


class ComparedOut(BaseModel):
    nutrient: str
    label: str
    kind: str
    unit: str
    lower: float | None
    upper: float | None
    a: SideOut
    b: SideOut
    source: CitedSourceOut


class DayTotalOut(BaseModel):
    key: str
    label: str
    unit: str
    a: NutrientOut
    b: NutrientOut
    meal_a: NutrientOut
    meal_b: NutrientOut


class DayEffectOut(BaseModel):
    model: ModelOut
    date: date
    other_meals: int = Field(description="Other meals logged that day, counted on both sides")
    compared: list[ComparedOut]
    totals: list[DayTotalOut]
    references_note: str | None


class LineOut(BaseModel):
    mid: list[float] = Field(description="Kilograms per day, day 0 first")
    low: list[float]
    high: list[float]


class DifferenceOut(BaseModel):
    weeks: int
    kg: float
    low: float
    high: float


class MeasuredFitOut(BaseModel):
    count: int
    mean_absolute_error_kg: float | None
    inside_band: int


class OptionOut(BaseModel):
    times_per_week: int
    daily_change_kcal: float
    line: LineOut
    difference: list[DifferenceOut] = Field(description="This change minus keeping the current pattern")
    measured: MeasuredFitOut | None


class MeasuredOut(BaseModel):
    day: int
    kg: float
    measured_at: datetime


class WeightEffectOut(BaseModel):
    model: ModelOut
    status: Literal["done", "not_run"]
    reasons: list[ReasonOut] = Field(description="Why the model was not run")
    cautions: list[ReasonOut] = Field(description="Why the model may not apply")
    start_date: date
    start_kg: float | None
    current: LineOut | None
    current_measured: MeasuredFitOut | None
    options: list[OptionOut] = Field(description="The swap 1 to 7 times a week")
    measurements: list[MeasuredOut] = Field(description="Weights you logged after this simulation")


class GiOut(BaseModel):
    gi: int
    low: int
    high: int
    rows: str
    item: str
    match: str
    basis: str
    note: str


class FoodLoadOut(BaseModel):
    name: str
    grams: float
    available_carbs_g: float | None
    gi: GiOut | None
    load: float | None
    low: float | None
    high: float | None
    band: Literal["low", "medium", "high"] | None
    why_unknown: str | None


class MealLoadOut(BaseModel):
    foods: list[FoodLoadOut]
    load: float | None = Field(description="Sum of the known foods; null when none is known")
    low: float | None
    high: float | None
    complete: bool
    band: Literal["low", "medium", "high"] | None
    unknown_foods: list[str]
    unknown_carbs_g: float | None


class CutOffsOut(BaseModel):
    low: int
    high: int


class GlycemicOut(BaseModel):
    model: ModelOut
    a: MealLoadOut
    b: MealLoadOut
    bigger: Literal["a", "b", "unclear"]
    cut_offs: CutOffsOut


class SavedComparisonOut(BaseModel):
    comparison_id: uuid.UUID
    times_per_week: int
    weeks: Weeks
    saved_at: datetime


class SimulationOut(BaseModel):
    scenario_id: uuid.UUID
    status: Literal["queued", "done", "blocked", "failed"]
    message: str | None
    created_at: datetime
    times_per_week: int
    weeks: Weeks
    twin_version: int = Field(description="The twin version this ran on")
    current_twin_version: int
    a: SimMealOut | None
    b: SimMealOut | None
    day: DayEffectOut | None
    weight: WeightEffectOut | None
    glycemic: GlycemicOut | None
    saved: SavedComparisonOut | None


class ComparisonRowOut(SavedComparisonOut):
    scenario_id: uuid.UUID
    original: str
    alternative: str


class SaveIn(BaseModel):
    times_per_week: int = Field(ge=1, le=7)
    weeks: Weeks


# ---- reading --------------------------------------------------------------------------------------------------


def _model(run: SimulationRun, assumptions: list[str]) -> ModelOut:
    c = card(run.kind)
    return ModelOut(**{**c, "model_id": run.model_id, "model_version": run.model_version}, assumptions=assumptions)


def _meal(raw: dict[str, Any]) -> SimMealOut:
    checks = [
        CheckOut(**{k: c[k] for k in ("check_type", "result", "rule", "sources")},
                 text=" ".join([c["text"], *c["notes"]]), rule_text=_rule_text(c["rule"]), queries_run=c["trace"])
        for c in raw["checks"]
    ]  # fmt: skip
    return SimMealOut(**{**raw, "checks": checks})


def _day_out(run: SimulationRun) -> DayEffectOut:
    i, o = run.inputs, run.outputs or {}
    notes = [
        f"The day is {i['date']}, with {i['other_meals']} other logged meal(s) counted on both sides.",
        "Only logged meals count, so the day may not be complete.",
        "Salt added while cooking or at the table is not counted.",
        "The energy reference covers every activity level when none is recorded.",
        "Sugars have no reference here, because the food records do not separate added sugars.",
    ]
    return DayEffectOut(
        model=_model(run, notes), date=i["date"], other_meals=i["other_meals"], compared=o["compared"],
        totals=o["totals"], references_note=i["references_note"],
    )  # fmt: skip


def _glycemic_out(run: SimulationRun) -> GlycemicOut:
    o = run.outputs or {}
    notes = [
        "Available carbohydrate is carbohydrate minus fibre.",
        "Some foods use the nearest food that was tested; each one says so.",
        "The cut-offs (10 and 20) were set for one serving of one food. A whole meal often passes 20.",
        "A food without a tested index is left out of the sum and named.",
    ]
    return GlycemicOut(model=_model(run, notes), **{k: o[k] for k in ("a", "b", "bigger", "cut_offs")})


async def _measurements(db: AsyncSession, user_id: uuid.UUID, start: date, after: datetime) -> list[MeasuredOut]:
    rows = await db.scalars(
        select(DailyRecord)
        .where(
            DailyRecord.user_id == user_id, DailyRecord.record_type == "weight", DailyRecord.replaced_by.is_(None),
            DailyRecord.deleted_at.is_(None), DailyRecord.confirmation_status == "confirmed",
            DailyRecord.event_time > after,
        )
        .order_by(DailyRecord.event_time)
    )  # fmt: skip
    out = []
    for r in rows.all():
        day = ((r.local_date or r.event_time.date()) - start).days
        if 0 < day <= HORIZON_DAYS and r.value is not None:
            out.append(MeasuredOut(day=day, kg=float(r.value), measured_at=r.event_time))
    return out


async def _weight_out(db: AsyncSession, sc: SimulationScenario, run: SimulationRun) -> WeightEffectOut:
    i, o = run.inputs, run.outputs or {}
    start = date.fromisoformat(sc.request["local_date"])
    if o["status"] != "done":
        return WeightEffectOut(
            model=_model(run, []), status="not_run", reasons=o["reasons"], cautions=i.get("cautions", []),
            start_date=start, start_kg=None, current=None, current_measured=None, options=[], measurements=[],
        )  # fmt: skip
    p = i["person"]
    measured_on = str(i["weight_measured_at"] or "")[:10]
    notes = [
        f"You start at {p['weight_kg']:g} kg (measured {measured_on}). "
        f"Height {p['height_cm']:g} cm, age {p['age']}, {p['sex']}.",
        i["pal_text"],
        i["energy_text"],
        "Your weight is taken as steady now, and everything else you eat and do stays the same.",
        f"One swap changes the meal by {i['swap_kcal']:+,.0f} kcal ({i['meal_kcal']['a']:,.0f} to "
        f"{i['meal_kcal']['b']:,.0f}). The weekly total is spread evenly over the days.",
        "Half of the energy comes from carbohydrate, before and after. Changes of salt are left out, because salt "
        "added in the kitchen is not recorded.",
    ]
    seen = await _measurements(db, sc.user_id, start, datetime.combine(start, time.min, UTC))
    points = [(m.day, m.kg) for m in seen]
    return WeightEffectOut(
        model=_model(run, notes), status="done", reasons=[], cautions=i.get("cautions", []), start_date=start,
        start_kg=o["start_kg"], current=o["current"],
        current_measured=MeasuredFitOut(**against_measurements(o["current"], points)) if points else None,
        options=[
            {**x, "measured": against_measurements(x["line"], points) if points else None} for x in o["options"]
        ],
        measurements=seen,
    )  # fmt: skip


def _saved(c: MealComparison) -> dict[str, Any]:
    s = c.settings or {}
    return {
        "comparison_id": c.comparison_id, "times_per_week": s["times_per_week"], "weeks": s["weeks"],
        "saved_at": c.created_at,
    }  # fmt: skip


async def _out(db: AsyncSession, sc: SimulationScenario) -> SimulationOut:
    runs = {
        r.kind: r
        for r in (await db.scalars(select(SimulationRun).where(SimulationRun.scenario_id == sc.scenario_id))).all()
    }
    saved = await db.scalar(select(MealComparison).where(MealComparison.scenario_id == sc.scenario_id))
    meals = sc.meals or {}
    done = sc.status == "done"
    return SimulationOut(
        scenario_id=sc.scenario_id, status=sc.status, message=sc.message, created_at=sc.created_at,
        times_per_week=sc.request["times_per_week"], weeks=sc.request["weeks"],
        twin_version=await versions(db, sc.state_id),
        current_twin_version=(await get_twin(db, sc.user_id)).current_version,
        a=_meal(meals["a"]) if meals else None, b=_meal(meals["b"]) if meals else None,
        day=_day_out(runs["day_effect"]) if done else None,
        weight=await _weight_out(db, sc, runs["weight_trajectory"]) if done else None,
        glycemic=_glycemic_out(runs["glycemic_load"]) if done else None,
        saved=SavedComparisonOut(**_saved(saved)) if saved else None,
    )  # fmt: skip


async def _owned(db: AsyncSession, user_id: uuid.UUID, scenario_id: uuid.UUID) -> SimulationScenario:
    sc: SimulationScenario | None = await db.scalar(
        select(SimulationScenario).where(
            SimulationScenario.scenario_id == scenario_id, SimulationScenario.user_id == user_id
        )
    )
    if sc is None:
        raise ApiError(404, "not_found", "This simulation does not exist.")
    if sc.status == "queued" and datetime.now(UTC) - sc.created_at > timedelta(
        seconds=2 * get_settings().simulation_timeout_s
    ):
        sc.status, sc.message = "failed", "The simulation did not finish. Your records are unchanged; try again."
        await db.commit()
    return sc


# ---- endpoints ------------------------------------------------------------------------------------------------


@router.post("", status_code=202, response_model=SimulationOut, responses=ERRORS)
async def simulate(body: SimulateIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> SimulationOut:
    """What if B instead of A? Queues the run; poll GET /simulations/{id} until the status is final."""
    if not get_settings().simulation_enabled:
        raise ApiError(409, "simulation_off", "Simulations are switched off on this server.")
    request = {
        "a": {"kind": body.a.kind, "id": str(body.a.id)}, "b": {"kind": body.b.kind, "id": str(body.b.id)},
        "times_per_week": body.times_per_week, "weeks": body.weeks, "local_date": _day(body.local_time),
    }  # fmt: skip

    async def work() -> SimulationOut:
        prior = await db.scalar(
            select(SimulationScenario).where(
                SimulationScenario.user_id == me.user_id, SimulationScenario.request_id == key
            )
        )
        if prior is not None:  # a retry that arrives before the first response was stored
            return await _out(db, prior)
        for choice in (body.a, body.b):
            if choice.kind == "logged":
                await own_meal(db, me.user_id, choice.id)
            elif await db.get(CatalogueMeal, choice.id) is None:
                raise ApiError(404, "meal_not_found", "This meal is not in the catalogue.")
        state = await latest_state(db, (await get_twin(db, me.user_id)).twin_id)
        if state is None:
            raise ApiError(409, "profile_needed", "Fill in your profile or log a meal first.")
        sc = SimulationScenario(
            scenario_id=uuid.uuid4(), user_id=me.user_id, state_id=state.state_id, request_id=key, request=request,
            status="queued",
        )  # fmt: skip
        db.add(sc)
        await db.commit()  # the worker must see the row
        try:
            await asyncio.to_thread(
                queue.enqueue, "app.simulation.job.run_simulation", str(sc.scenario_id),
                get_settings().simulation_timeout_s + 10, scenario_id=str(sc.scenario_id),
            )  # fmt: skip
        except Exception:
            log.exception("enqueue failed")
            sc.status, sc.message = "failed", "The simulation service is not reachable. Try again in a moment."
            await db.commit()
        await db.refresh(sc)
        return await _out(db, sc)

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /simulations", key=key, payload=request, model=SimulationOut, work=work
    )


@router.get("/comparisons", response_model=list[ComparisonRowOut], responses=ERRORS)
async def comparisons(me: Me, db: DB, limit: int = Query(default=20, ge=1, le=100)) -> list[ComparisonRowOut]:
    """Saved comparisons, newest first."""
    rows = await db.scalars(
        select(MealComparison)
        .join(SimulationScenario, SimulationScenario.scenario_id == MealComparison.scenario_id)
        .where(SimulationScenario.user_id == me.user_id)
        .order_by(MealComparison.created_at.desc())
        .limit(limit)
    )
    return [
        ComparisonRowOut(
            **_saved(c), scenario_id=c.scenario_id, original=c.original["name"], alternative=c.alternative["name"]
        )
        for c in rows.all()
    ]


@router.get("/{scenario_id}", response_model=SimulationOut, responses=ERRORS)
async def read(scenario_id: uuid.UUID, me: Me, db: DB) -> SimulationOut:
    return await _out(db, await _owned(db, me.user_id, scenario_id))


@router.post("/{scenario_id}/save", status_code=201, response_model=SimulationOut, responses=ERRORS)
async def save(
    scenario_id: uuid.UUID, body: SaveIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)
) -> SimulationOut:
    """Keep this comparison. Saving it again only updates the chosen times per week and weeks."""

    async def work() -> SimulationOut:
        sc = await _owned(db, me.user_id, scenario_id)
        if sc.status != "done" or not sc.meals:
            raise ApiError(409, "nothing_to_save", "Only a finished simulation can be saved.")
        row = await db.scalar(select(MealComparison).where(MealComparison.scenario_id == scenario_id).with_for_update())
        if row is None:
            row = MealComparison(
                comparison_id=uuid.uuid4(), state_id=sc.state_id, scenario_id=scenario_id, original=sc.meals["a"],
                alternative=sc.meals["b"],
            )  # fmt: skip
            db.add(row)
        row.settings = body.model_dump()
        await db.flush()
        return await _out(db, sc)

    return await run_once(
        db, user_id=me.user_id, endpoint=f"POST /simulations/{scenario_id}/save", key=key, payload=body.model_dump(),
        model=SimulationOut, work=work,
    )  # fmt: skip
