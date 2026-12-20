"""Arrangement A0: every role of the recommendation, implemented with fixed rules and recorded data only."""

import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CatalogueMeal, CatalogueMealItem, DigitalTwin, FoodAlias
from app.nutrition.calculator import Item, totals
from app.nutrition.nutrients import CORE
from app.nutrition.service import foods_by_id, per_100g
from app.recommend import dietary
from app.recommend.interfaces import (
    Candidate,
    CandidateItem,
    CheckRun,
    Context,
    Excluded,
    IKnowledgeEvidenceService,
    Ranked,
    Reason,
)
from app.safety import checks
from app.safety.checks import Check, Ingredient, Verdict
from app.safety.dri import Dri, age_on
from app.safety.signature import mentions, version_check

RANKING_VERSION = "ranking-2"  # 2: the user's answers on earlier suggestions (INC-05)
DECLINED_DAYS = 30
PASSING_REASONS = {"not_hungry", "no_time", "ate_something_else"}  # about that day, not about the meal
COST = {"low": 1, "medium": 2, "high": 3}
_BUDGET_WORDS = {
    "low": ("low", "cheap", "tight", "small", "student"),
    "medium": ("medium", "moderate", "average", "normal"),
    "high": ("high", "flexible", "large", "no limit"),
}


class CataloguePlanner:
    """INutritionPlanner: meals and portions from the catalogue, totals from FoodData Central values."""

    async def candidates(self, db: AsyncSession) -> list[Candidate]:
        meals = (await db.scalars(select(CatalogueMeal).order_by(CatalogueMeal.slug))).all()
        rows = (await db.scalars(select(CatalogueMealItem).order_by(CatalogueMealItem.seq))).all()
        foods = await foods_by_id(db, [r.food_id for r in rows])
        values = await per_100g(db, foods.keys())
        aliases: dict[uuid.UUID, list[str]] = defaultdict(list)
        for food_id, alias in (
            await db.execute(select(FoodAlias.food_id, FoodAlias.alias).where(FoodAlias.food_id.in_(foods.keys())))
        ).all():
            aliases[food_id].append(alias)
        by_meal: dict[uuid.UUID, list[CatalogueMealItem]] = defaultdict(list)
        for r in rows:
            by_meal[r.catalogue_meal_id].append(r)
        out = []
        for m in meals:
            if (m.tags or {}).get("retired"):
                continue
            kg = {(x.get("ingredient"), x.get("kg_id")): x for x in (m.kg_ingredients or [])}
            items = []
            for r in by_meal.get(m.catalogue_meal_id, []):
                food, k = foods[r.food_id], kg.get((r.ingredient_name, r.kg_entity_id), {})
                items.append(
                    CandidateItem(
                        name=r.ingredient_name or food.food_name,
                        grams=r.unit_grams or r.quantity or Decimal(0),
                        food_id=r.food_id,
                        fdc_id=food.source_id,
                        fdc_name=food.food_name,
                        category=food.category,
                        kg_id=r.kg_entity_id,
                        kg_name=k.get("kg_name"),
                        contains=tuple((c["id"], c["name"]) for c in k.get("contains", [])),
                        aliases=tuple(sorted(aliases.get(r.food_id, []))),
                    )
                )
            if not items:
                continue
            tags = m.tags or {}
            calc = [Item(i.name, i.grams, values.get(i.food_id, {})) for i in items]
            out.append(
                Candidate(
                    meal_id=m.catalogue_meal_id, slug=m.slug or str(m.catalogue_meal_id), name=m.name,
                    name_ar=tags.get("name_ar"), cuisine=m.cuisine, meal_types=tuple(tags.get("meal_types", [])),
                    tags=tuple(tags.get("tags", [])), cost_level=tags.get("cost_level"), reviewed=m.reviewed,
                    source=m.source, items=tuple(items), totals=totals(calc, CORE),
                )
            )  # fmt: skip
        return out


def ingredients(candidate: Candidate) -> list[Ingredient]:
    return [
        Ingredient(i.name, i.kg_id, tuple(c[0] for c in i.contains), names=(i.kg_name,) if i.kg_name else ())
        for i in candidate.items
    ]


class RuleSafetyChecker:
    """IClinicalSafetyChecker and IFinalValidator: checks 1-4 from the graph's facts and the reference values."""

    def __init__(self, evidence: IKnowledgeEvidenceService, dri: Dri) -> None:
        self.evidence = evidence
        self.dri = dri

    def allergy_conflict(self, candidate: Candidate, ctx: Context) -> Check | None:
        """Mandatory exclusion before ranking: the allergy check alone, returned only when it FAILED."""
        items = ingredients(candidate)
        body, owner = checks.payload(items, ctx.snapshot, [])
        kg, error = self.evidence.ask(body)
        result = checks.allergies(items, owner, ctx.snapshot, kg, error)
        if result.result != "FAILED":
            return None
        result.trace = _trace(kg)
        return result

    def check(self, candidate: Candidate, ctx: Context) -> CheckRun:
        items = ingredients(candidate)
        meds = checks.active_medicines(ctx.snapshot, ctx.local_date)
        body, owner = checks.payload(items, ctx.snapshot, meds[: checks.MAX_KG_MEDICINES])
        kg, error = self.evidence.ask(body)
        studies: list[dict[str, Any]] = []
        study_trace: list[dict[str, Any]] = []
        if kg is not None and meds:
            try:
                studies, study_trace = self.evidence.name_studies(items, meds[: checks.MAX_KG_MEDICINES])
            except Exception as exc:
                kg, error = None, f"The knowledge graph did not answer ({type(exc).__name__})."
        foods = checks.foods_known(items, kg, error)
        allergy = checks.allergies(items, owner, ctx.snapshot, kg, error)
        medicine = checks.medicines(meds, kg, error, studies)
        foods.trace = _trace(kg)  # one graph request answers checks 1-3; its queries are stored once, here
        medicine.trace = _slim(study_trace)
        limits = checks.clinical_limits(ctx.snapshot, candidate.totals, ctx.today, ctx.local_date, self.dri)
        return CheckRun([foods, allergy, medicine, limits], _timing(kg))

    def validate(self, candidate: Candidate, ctx: Context) -> tuple[CheckRun, Verdict]:
        run = self.check(candidate, ctx)
        return run, checks.verdict(run.checks)


def _slim(trace: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{"cypher": t["cypher"], "params": t.get("params"), "rows": t.get("rows")} for t in trace]


def _trace(kg: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    return _slim(kg.get("query_trace", [])) if kg else []


def _timing(kg: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Label timing as source text (R7): never a schedule."""
    out = []
    for t in kg["meal_timing"] if kg else []:
        if t.get("rules"):
            out.append(
                {
                    "medication": t["medication"],
                    "product": (t.get("selected_product") or {}).get("title"),
                    "statements": [
                        {
                            "summary": (r.get("plain") or {}).get("text") or r["kind"],
                            "limits": (r.get("plain") or {}).get("limits"),
                            "text": r["evidence_text"],
                            "source_url": r["source_url"],
                        }
                        for r in t["rules"]
                    ],
                }
            )
    return out


class TwinVersionGuard:
    """IStateVersionGuard (check 5). The coordinator calls it with the twin row locked, just before release."""

    async def check(self, db: AsyncSession, ctx: Context) -> Check:
        current = await db.scalar(
            select(DigitalTwin.current_version)
            .where(DigitalTwin.user_id == ctx.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return version_check(ctx.version, int(current or 0))


class LifestyleContext:
    """ILifestyleAdvisor: which lifestyle records of the last 7 days were used, and which are missing (FR27).

    Everything is read from the twin version the request runs on. Only the activity level has a sourced use: it selects
    the energy equation shown beside the meal. No source on file turns steps, exercise, sleep, stress or a routine into
    a meal rule, so those are shown as recorded but not used. Nothing is assumed for a missing kind.
    """

    DAYS = 7
    KINDS = (
        ("activity_level", "activity level"),
        ("exercise_min", "exercise"),
        ("steps", "steps"),
        ("sleep_min", "sleep"),
        ("stress", "stress"),
        ("routines", "routine"),
    )

    def context(self, ctx: Context) -> dict[str, Any]:
        days = recent_lifestyle_days(ctx.snapshot, ctx.local_date, self.DAYS)
        used, recorded, missing = [], [], []
        for key, label in self.KINDS:
            latest = next(((d, day[key]) for d, day in days if day.get(key) is not None), None)
            if key == "exercise_min" and latest is None:  # a distance whose time is not known
                key = "exercise_km"
                latest = next(((d, day[key]) for d, day in days if day.get(key) is not None), None)
            if latest is None:
                missing.append(label)
                continue
            row = {"kind": label, "date": latest[0], "text": _lifestyle_text(key, latest[1])}
            if key == "activity_level" and checks.energy_need(ctx.snapshot, ctx.local_date, self.dri) is not None:
                used.append(row | {"use": "It selects the equation for your estimated daily energy need."})
            else:
                recorded.append(row)
        return {"used": used, "recorded_not_used": recorded, "unavailable": missing}

    def __init__(self, dri: Dri) -> None:
        self.dri = dri


def recent_lifestyle_days(snapshot: Mapping[str, Any], day: date, window: int) -> list[tuple[str, dict[str, Any]]]:
    """The twin's lifestyle days inside the window that ends on `day`, newest first."""
    first = (day - timedelta(days=window - 1)).isoformat()
    days = snapshot.get("lifestyle", {}).get("days", {})
    return [(d, days[d]) for d in sorted(days, reverse=True) if first <= d <= day.isoformat()]


def _lifestyle_text(key: str, value: Any) -> str:
    if key == "activity_level":
        return str(value).replace("_", " ")
    if key in ("exercise_min", "sleep_min"):
        hours, minutes = divmod(round(float(value)), 60)
        return " ".join(p for p in (f"{hours} h" if hours else "", f"{minutes} min" if minutes else "") if p) or "0 min"
    if key == "exercise_km":
        return f"{value} km"
    if key == "steps":
        return f"{float(value):,.0f} steps"
    if key == "stress":
        return f"{value} of 10"
    return ", ".join(value)


def budget_level(text: str | None) -> str | None:
    """The budget is free text. Only a plain level is used; an amount of money cannot be compared without prices."""
    words = (text or "").casefold()
    found = [lvl for lvl, names in _BUDGET_WORDS.items() if any(re.search(rf"\b{n}\b", words) for n in names)]
    return found[0] if len(found) == 1 else None


class PreferenceRules:
    """IPreferenceCultureAdvisor: mandatory exclusions first, then a deterministic score.

    The points are a product choice, not a health claim; they only order meals that are allowed.
    """

    def __init__(self, dri: Dri) -> None:
        self.dri = dri

    def unusable_rules(self, ctx: Context, candidates: Sequence[Candidate]) -> list[str]:
        return [r for r in _prefs(ctx, "dietary_rule") if dietary.parse(r, candidates) is None]

    def exclude(self, candidates: Sequence[Candidate], ctx: Context) -> tuple[list[Candidate], list[Excluded]]:
        rules = {r: p for r in _prefs(ctx, "dietary_rule") if (p := dietary.parse(r, candidates)) is not None}
        kept, out = [], []
        for c in candidates:
            broken = dietary.violation(c, rules)
            disliked = dislike_hit(c, ctx.snapshot)
            if broken:
                out.append(Excluded(c, "RULE_EXCLUDED", broken))
            elif c.meal_id in ctx.rejected:
                out.append(Excluded(c, "REJECTED", "A dietitian rejected this meal for you."))
            elif disliked:
                out.append(Excluded(c, "RANKED_OUT", f"You do not like {disliked}."))
            else:
                kept.append(c)
        return kept, out

    def rank(self, candidates: Sequence[Candidate], ctx: Context) -> list[Ranked]:
        scored = [Ranked(c, *self._score(c, candidates, ctx)) for c in candidates]
        return sorted(scored, key=lambda r: (-r.score, r.candidate.slug))

    def _score(self, c: Candidate, pool: Sequence[Candidate], ctx: Context) -> tuple[float, tuple[Reason, ...]]:
        points, why = 0.0, []
        liked = [t for t in _prefs(ctx, "like") if any(mentions(t, (*i.names, c.name)) for i in c.items)]
        if liked:
            points += min(1.5 * len(liked), 3.0)
            why.append(Reason(f"It matches what you like: {', '.join(liked)}.", "twin:preferences.like"))
        if c.cuisine and any(mentions(t, [c.cuisine]) for t in _prefs(ctx, "cuisine")):
            points += 2.0
            why.append(Reason(f"It is {c.cuisine} food, a cuisine you chose.", "twin:preferences.cuisine"))
        available = _prefs(ctx, "availability")
        if available:
            have = [i for i in c.items if any(mentions(t, i.names) for t in available)]
            points += 1.5 * len(have) / len(c.items)
            if have:
                why.append(
                    Reason(
                        f"You listed {len(have)} of its {len(c.items)} ingredients as available.",
                        "twin:preferences.availability",
                    )
                )
        level = budget_level(ctx.snapshot.get("context", {}).get("budget"))
        if level and c.cost_level in COST:
            if COST[c.cost_level] <= COST[level]:
                points += 1.0
                why.append(
                    Reason(
                        f"Its estimated cost level ({c.cost_level}) fits your {level} budget.", "twin:context.budget"
                    )
                )
            else:
                points -= 2.0
        goal, text = self._goal(c, pool, ctx)
        points += goal
        if text:
            why.append(text)
        density = _fibre_density(c)
        ref = self.dri.find("fibre", "AI_DENSITY", _age(ctx), None)
        if density is not None and ref is not None and ref.lower is not None and density >= ref.lower:
            low = _low_fibre_days(ctx, ref.lower)
            points += 2.0 if low else 1.0
            extra = " Your recent logged days were below that." if low else ""
            why.append(
                Reason(
                    f"It has {density:.0f} g of fibre per 1,000 kcal; the fibre reference is based on "
                    f"{ref.lower:.0f} g."
                    f"{extra}",
                    "calculation:fibre;source:dri.fibre",
                )
            )
        shares = checks.references(c.totals, ctx.snapshot, ctx.local_date, self.dri)
        points += 0.5 * sum(1 for s in shares if s["kind"] == "AMDR" and s["status"] == "within")
        if c.meal_id in ctx.recent:
            points -= 2.0  # variety
        answer, liked_it = self._feedback(c, ctx)
        points += answer
        if liked_it:
            why.append(liked_it)
        return round(points, 3), tuple(why)

    def _feedback(self, c: Candidate, ctx: Context) -> tuple[float, Reason | None]:
        """The user's newest answer on this meal. It orders meals; it never allows or blocks one."""
        mine = [f for f in ctx.snapshot.get("feedback", []) if f["catalogue_meal_id"] == str(c.meal_id)]
        if not mine:
            return 0.0, None
        last = mine[0]  # newest first
        if last["rating"] is not None and last["rating"] >= 4:
            return 1.5, Reason(f"You rated this meal {last['rating']} of 5.", "twin:feedback")
        if last["rating"] is not None and last["rating"] <= 2:
            return -3.0, None
        on = datetime.fromisoformat(last["event_time"]).date()
        about_the_meal = not last["reasons"] or not set(last["reasons"]) <= PASSING_REASONS
        if last["answer"] == "declined" and about_the_meal and (ctx.local_date - on).days <= DECLINED_DAYS:
            return -3.0, None
        return 0.0, None

    def _goal(self, c: Candidate, pool: Sequence[Candidate], ctx: Context) -> tuple[float, Reason | None]:
        goals = [g["goal_type"] for g in ctx.snapshot.get("goals", [])]
        energy = c.totals["energy_kcal"]
        if not energy.complete or energy.value is None:
            return 0.0, None
        known = sorted(float(p.totals["energy_kcal"].value or 0) for p in pool if p.totals["energy_kcal"].complete)
        below = sum(1 for k in known if k < float(energy.value)) / max(len(known) - 1, 1)
        for goal, share, word in (("weight_loss", 1 - below, "lower"), ("weight_gain", below, "higher")):
            if goal in goals:
                text = (
                    f"It has {float(energy.value):.0f} kcal, in the {word} half of the meals you can have, "
                    "which fits your "
                    f"goal to {'lose' if goal == 'weight_loss' else 'gain'} weight."
                )
                return 2 * share, Reason(text, "twin:goals;calculation:energy") if share >= 0.5 else None
        return 0.0, None


def _prefs(ctx: Context, kind: str) -> list[str]:
    return list(ctx.snapshot.get("preferences", {}).get(kind, []))


def _age(ctx: Context) -> int | None:
    return age_on(ctx.snapshot.get("person", {}).get("date_of_birth"), ctx.local_date)


def _fibre_density(c: Candidate) -> float | None:
    fibre, energy = c.totals["fibre"], c.totals["energy_kcal"]
    if not (fibre.complete and energy.complete) or fibre.value is None or not energy.value:
        return None
    return float(fibre.value / energy.value * 1000)


def _low_fibre_days(ctx: Context, reference: float) -> bool:
    """Over the twin's recent complete days, was logged fibre below the reference density?"""
    days = [d["nutrients"] for d in ctx.snapshot.get("intake", {}).get("days", {}).values() if d.get("complete")]
    kcal = sum(float(d.get("energy_kcal") or 0) for d in days)
    return kcal > 0 and sum(float(d.get("fibre") or 0) for d in days) / kcal * 1000 < reference


def dislike_hit(c: Candidate, snapshot: Mapping[str, Any]) -> str | None:
    for term in snapshot.get("preferences", {}).get("dislike", []):
        if any(mentions(term, (*i.names, c.name)) for i in c.items):
            return str(term)
    return None
