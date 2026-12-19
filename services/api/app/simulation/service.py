"""Runs one "what if" (FR18, FR19, UC20): safety first, then the three models, everything stored (NFR11).

Reads the user's records; writes only simulation_scenario and simulation_run. A meal or the twin is never changed.
"""

import asyncio
import uuid
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.errors import ApiError
from app.core.config import get_settings
from app.db.models import Meal, SimulationRun, SimulationScenario, TwinState
from app.kg.bridge import get_allergens, get_kg
from app.nutrition.calculator import Item, totals
from app.nutrition.intake import current_meals, day_totals, items_by_meal
from app.nutrition.nutrients import CORE
from app.nutrition.service import foods_by_id, per_100g
from app.recommend.interfaces import Candidate, CandidateItem, Context
from app.recommend.roles import CataloguePlanner, PreferenceRules, RuleSafetyChecker, recent_lifestyle_days
from app.recommend.service import load_context
from app.safety.checks import Check
from app.safety.dri import age_on, get_dri
from app.safety.evidence import KnowledgeEvidence
from app.safety.signature import mentions
from app.simulation import day_effect, glycemic, population, weight_effect
from app.simulation.cards import card

MODELS: dict[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    "day_effect": day_effect.run,
    "weight_trajectory": weight_effect.run,
    "glycemic_load": glycemic.run,
}
MEAL_WORD = {None: "meal", "breakfast": "breakfast", "lunch": "lunch", "dinner": "dinner", "snack": "snack"}


def replay(run: SimulationRun) -> dict[str, Any]:
    """The same stored input through the same model: the same numbers."""
    if run.inputs.get("not_run"):
        return {"status": "not_run", "reasons": run.inputs["not_run"]}
    return MODELS[run.kind](run.inputs)


async def own_meal(db: AsyncSession, user_id: uuid.UUID, meal_id: uuid.UUID) -> Meal:
    meal: Meal | None = await db.scalar(current_meals(user_id).where(Meal.meal_id == meal_id))
    if meal is None:
        raise ApiError(404, "meal_not_found", "This meal is not in your log any more.")
    return meal


async def _logged(db: AsyncSession, meal: Meal, catalogue: list[Candidate]) -> tuple[Candidate, list[Item]]:
    """A logged meal in the shape the checks read. A food gets its graph entry only when the catalogue already links
    the same FoodData Central record; otherwise its ingredients stay unknown."""
    linked = {i.food_id: i for c in catalogue for i in c.items}
    rows = (await items_by_meal(db, [meal.meal_id])).get(meal.meal_id, [])
    foods = await foods_by_id(db, [r.food_id for r in rows if r.food_id])
    values = await per_100g(db, foods.keys())
    items, calc = [], []
    for r in rows:
        food = foods.get(r.food_id) if r.food_id else None
        grams = r.confirmed_grams
        name = food.food_name if food else "Unmatched food"
        calc.append(Item(name, grams or Decimal(0), values.get(food.food_id, {}) if food and grams is not None else {}))
        known = linked.get(food.food_id) if food else None
        items.append(
            CandidateItem(
                name=name, grams=grams or Decimal(0), food_id=food.food_id if food else r.food_item_id,
                fdc_id=food.source_id if food else "", fdc_name=name, category=food.category if food else None,
                kg_id=known.kg_id if known else None, kg_name=known.kg_name if known else None,
                contains=known.contains if known else (),
            )
        )  # fmt: skip
    day = f" on {meal.local_date.day} {meal.local_date:%B}" if meal.local_date else ""
    return Candidate(
        meal_id=meal.meal_id, slug=str(meal.meal_id), name=f"Your {MEAL_WORD.get(meal.meal_type, 'meal')}{day}",
        name_ar=None, cuisine=None, meal_types=(meal.meal_type,) if meal.meal_type else (), tags=(), cost_level=None,
        reviewed=True, source="your log", items=tuple(items), totals=totals(calc, CORE),
    ), calc  # fmt: skip


async def _catalogue_items(db: AsyncSession, c: Candidate) -> list[Item]:
    values = await per_100g(db, [i.food_id for i in c.items])
    return [Item(i.name, i.grams, values.get(i.food_id, {})) for i in c.items]


def _named_allergen(c: Candidate, ctx: Context) -> Check | None:
    """A logged food that is not in the graph but carries a recorded allergen in its own name."""
    table = get_allergens()
    hits = []
    for a in ctx.snapshot.get("allergies", {}).get("items", []):
        group = a.get("kg_group")
        words = [a["allergen"], *(w for w, g in table.aliases.items() if group and g == group)]
        hits += [
            (i.name, a["allergen"]) for i in c.items if i.kg_id is None and any(mentions(w, [i.name]) for w in words)
        ]
    if not hits:
        return None
    text = " ".join(f'"{food}" names your recorded {allergen} allergy.' for food, allergen in dict.fromkeys(hits))
    return Check("allergies", "FAILED", text)


def check_meal(checker: RuleSafetyChecker, rules: PreferenceRules, c: Candidate, ctx: Context,
               catalogue: list[Candidate]) -> dict[str, Any]:  # fmt: skip
    """The same checks a suggestion goes through, and what they mean for a simulation."""
    checks = checker.check(c, ctx).checks
    if (named := _named_allergen(c, ctx)) is not None:
        checks = [named if x.check_type == "allergies" and x.result != "FAILED" else x for x in checks]
    pool = [c, *(x for x in catalogue if x.meal_id != c.meal_id)]  # the rule parser learns its words from the pool
    broken = next(
        (x.reason for x in rules.exclude(pool, ctx)[1]
         if x.candidate.meal_id == c.meal_id and x.outcome in ("RULE_EXCLUDED", "REJECTED")), None,
    )  # fmt: skip
    results = {x.result for x in checks}
    if "FAILED" in results or broken:
        outcome = "blocked"
    elif "ERROR" in results:
        outcome = "not_checked"
    else:
        outcome = "not_cleared" if "UNRESOLVED" in results else "checks_passed"
    return {
        "outcome": outcome,
        "rule_broken": broken,
        "checks": [x.as_dict() | {"trace": len(x.trace)} for x in checks],
    }


def _meal_json(c: Candidate, choice: Mapping[str, Any], safety: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": choice["kind"], "id": choice["id"], "name": c.name, "name_ar": c.name_ar, "reviewed": c.reviewed,
        "items": [
            {"food_id": str(i.food_id), "name": i.name, "grams": float(i.grams), "fdc_id": i.fdc_id,
             "food_name": i.fdc_name}
            for i in c.items
        ],
        "energy": c.totals["energy_kcal"].as_dict(),
        **safety,
    }  # fmt: skip


async def recorded_energy(db: AsyncSession, user_id: uuid.UUID, day: date) -> list[float]:
    """Energy of each complete logged day in the two weeks before `day`."""
    start = day - timedelta(days=weight_effect.RECORDED_WINDOW)
    meals = (await db.scalars(current_meals(user_id).where(Meal.local_date >= start, Meal.local_date < day))).all()
    sums = [totals(items, ("energy_kcal",))["energy_kcal"] for _, items in (await day_totals(db, meals)).values()]
    return [float(t.value) for t in sums if t.complete and t.value is not None]


def _weight_input(
    ctx: Context, a: Candidate, b: Candidate, recorded: list[float], today: date
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    reasons, cautions = population.weight_model(ctx.snapshot, today)
    if not reasons:
        gaps = [c.name for c in (a, b) if not c.totals["energy_kcal"].complete]
        if gaps:
            reasons = [
                {"code": "energy_unknown", "fix": None,
                 "text": f"The energy of {' and '.join(gaps)} is not fully known, so its effect cannot be estimated."}
            ]  # fmt: skip
    if reasons:
        return {"not_run": reasons}, []
    person = ctx.snapshot["person"]
    age = age_on(person["date_of_birth"], today)
    assert age is not None  # the population check refused otherwise
    kcal = {k: float(c.totals["energy_kcal"].value or 0) for k, c in (("a", a), ("b", b))}
    levels = [d["activity_level"] for _, d in recent_lifestyle_days(ctx.snapshot, today, 7) if d.get("activity_level")]
    body = {
        "age": age, "sex": person["sex"], "height_cm": float(person["height_cm"]),
        "weight_kg": float(person["weight_kg"]),
    }  # fmt: skip
    base = weight_effect.baseline(
        **body, levels=levels, recorded_kcal=recorded, dri=get_dri(),
        pal_table=weight_effect.pal_values(get_settings().science_data_dir),
    )  # fmt: skip
    return {
        "person": body, **base, "swap_kcal": round(kcal["b"] - kcal["a"], 2), "meal_kcal": kcal,
        "weight_measured_at": person.get("weight_measured_at"), "days": weight_effect.HORIZON_DAYS,
    }, cautions  # fmt: skip


def _load_items(c: Candidate, calc: list[Item], gi: Mapping[str, Any]) -> list[dict[str, Any]]:
    def text(item: Item, key: str) -> str | None:
        value = item.per_100g.get(key)
        return None if value is None else str(value)

    return [
        {"name": food.name, "grams": str(food.grams), "carbohydrate_100g": text(item, "carbohydrate"),
         "fibre_100g": text(item, "fibre"), "gi": gi.get(food.fdc_id)}
        for food, item in zip(c.items, calc, strict=True)
    ]  # fmt: skip


async def run_scenario(db: AsyncSession, scenario_id: uuid.UUID) -> str:
    sc = await db.get(SimulationScenario, scenario_id, with_for_update=True)
    if sc is None or sc.status != "queued":
        await db.rollback()
        return "skipped"
    await db.commit()
    request, today = sc.request, date.fromisoformat(sc.request["local_date"])
    catalogue = await CataloguePlanner().candidates(db)
    meals: dict[str, Candidate] = {}
    calc: dict[str, list[Item]] = {}
    logged: dict[str, Meal] = {}
    for side in ("a", "b"):
        choice = request[side]
        if choice["kind"] == "logged":
            logged[side] = await own_meal(db, sc.user_id, uuid.UUID(choice["id"]))
            meals[side], calc[side] = await _logged(db, logged[side], catalogue)
        else:
            found = next((c for c in catalogue if str(c.meal_id) == choice["id"]), None)
            if found is None:
                raise ApiError(404, "meal_not_found", "This meal is not in the catalogue any more.")
            meals[side], calc[side] = found, await _catalogue_items(db, found)
    if any(not c.items for c in meals.values()):
        raise ApiError(409, "meal_empty", "One of the meals has no foods.")

    # The day both meals are placed in: the day meal A was eaten, else today. A logged meal being swapped is left out.
    day = next((m.local_date for s, m in sorted(logged.items()) if m.local_date), today)
    others = (
        await db.scalars(
            current_meals(sc.user_id).where(
                Meal.local_date == day, Meal.meal_id.not_in([m.meal_id for m in logged.values()])
            )
        )
    ).all()
    other_items = (await day_totals(db, others)).get(day, (0, []))[1]
    ctx = await load_context(db, sc.user_id, {"local_date": day.isoformat()})
    ctx = Context(**{**ctx.__dict__, "today": totals(other_items, CORE), "today_meals": len(others)})
    sc.state_id = ctx.state_id
    recorded = await recorded_energy(db, sc.user_id, today)
    await db.commit()  # nothing is held while the rules and models run

    dri = get_dri()
    checker, rules = RuleSafetyChecker(KnowledgeEvidence(get_kg()), dri), PreferenceRules(dri)
    shown = {}
    for side, c in meals.items():
        safety = await asyncio.to_thread(check_meal, checker, rules, c, ctx, catalogue)
        shown[side] = _meal_json(c, request[side], safety)
    sc.meals = shown
    stop = [
        s for s in ("b", "a")
        if shown[s]["outcome"] == "blocked" and not (s == "a" and s in logged)  # a meal already eaten is a record
    ]  # fmt: skip
    error = [s for s in ("b", "a") if shown[s]["outcome"] == "not_checked"]
    if stop:
        meal = shown[stop[0]]
        why = meal["rule_broken"] or " ".join(x["text"] for x in meal["checks"] if x["result"] == "FAILED")
        sc.status, sc.message = "blocked", f"{meal['name']} is not simulated. {why}"
        await db.commit()
        return sc.status
    if error:
        sc.status = "failed"
        sc.message = "The meal checks could not run, so nothing is simulated. Nothing was changed; try again."
        await db.commit()
        return sc.status

    refs, refs_note = day_effect.references(ctx.snapshot, day, dri)
    gi = glycemic.gi_values(get_settings().science_data_dir)
    weight, cautions = _weight_input(ctx, meals["a"], meals["b"], recorded, today)
    inputs: dict[str, dict[str, Any]] = {
        "day_effect": {
            "date": day.isoformat(), "day": day_effect.as_input(other_items), "other_meals": len(others),
            "a": day_effect.as_input(calc["a"]), "b": day_effect.as_input(calc["b"]), "references": refs,
            "references_note": refs_note,
        },
        "weight_trajectory": weight | {"cautions": cautions},
        "glycemic_load": {s: _load_items(meals[s], calc[s], gi) for s in ("a", "b")},
    }  # fmt: skip
    for kind, data in inputs.items():
        run = SimulationRun(
            run_id=uuid.uuid4(), user_id=sc.user_id, state_id=ctx.state_id, scenario_id=sc.scenario_id, kind=kind,
            inputs=data, model_id=card(kind)["model_id"], model_version=card(kind)["model_version"],
        )  # fmt: skip
        run.outputs = await asyncio.to_thread(replay, run)
        db.add(run)
    sc.status = "done"
    await db.commit()
    return sc.status


async def versions(db: AsyncSession, state_id: uuid.UUID) -> int:
    return int(await db.scalar(select(TwinState.version).where(TwinState.state_id == state_id)) or 0)
