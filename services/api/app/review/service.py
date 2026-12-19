"""Professional review (UC23, FR37): a dietitian's decision on a released suggestion, kept beside the original.

Review never takes part in a release: nothing here is read before a suggestion is shown. A revision is a new candidate.
It goes through the same checks and the same final validator as every suggestion, on the person's current twin version,
and only a revision that passes all of them is shown to the person as a meal.
"""

import asyncio
import uuid
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.errors import ApiError
from app.db.models import ProfessionalReview, Recommendation, TwinState
from app.kg.bridge import get_kg
from app.nutrition.calculator import Item, totals
from app.nutrition.nutrients import CORE
from app.nutrition.service import foods_by_id, per_100g
from app.recommend import dietary
from app.recommend.explain import totals_out
from app.recommend.interfaces import Candidate, CandidateItem, Context
from app.recommend.roles import CataloguePlanner, PreferenceRules, RuleSafetyChecker, TwinVersionGuard, dislike_hit
from app.recommend.service import ENGINE_VERSION, MAX_RECHECKS, load_context
from app.safety.dri import get_dri
from app.safety.evidence import KnowledgeEvidence
from app.safety.signature import changed_parts
from app.twin.service import get_twin, latest_state


@dataclass(frozen=True)
class RevisedItem:
    food_id: uuid.UUID
    grams: float


def known_foods(pool: list[Candidate]) -> dict[uuid.UUID, CandidateItem]:
    """Foods whose graph entry is known, because a catalogue meal uses them. One food listed with different entries
    keeps all of them, so an allergen in any of them still counts."""
    found: dict[uuid.UUID, CandidateItem] = {}
    for item in (i for c in pool for i in c.items):
        have = found.get(item.food_id)
        if have is None or have.kg_id is None:
            found[item.food_id] = item
            continue
        extra = [(item.kg_id, item.kg_name or item.name)] if item.kg_id and item.kg_id != have.kg_id else []
        merged = dict([*extra, *item.contains, *have.contains])
        found[item.food_id] = replace(have, contains=tuple(merged.items()))
    return found


async def build_candidate(db: AsyncSession, name: str, items: list[RevisedItem], pool: list[Candidate]) -> Candidate:
    foods = await foods_by_id(db, [i.food_id for i in items])
    if len(foods) != len({i.food_id for i in items}):
        raise ApiError(422, "unknown_food", "One of these foods does not exist.", "revised_items")
    values, known = await per_100g(db, foods.keys()), known_foods(pool)
    parts = []
    for i in items:
        food, grams, base = foods[i.food_id], Decimal(str(i.grams)), known.get(i.food_id)
        if base is not None:
            parts.append(replace(base, grams=grams))
            continue
        # without a graph entry the food stays unknown, and the "foods known" check does not clear the meal
        parts.append(
            CandidateItem(
                name=food.food_name, grams=grams, food_id=food.food_id, fdc_id=food.source_id,
                fdc_name=food.food_name, category=food.category, kg_id=None, kg_name=None,
            )
        )  # fmt: skip
    calc = [Item(p.name, p.grams, values.get(p.food_id, {})) for p in parts]
    return Candidate(
        meal_id=uuid.uuid4(), slug="dietitian-revision", name=f"{name} (revised)", name_ar=None, cuisine=None,
        meal_types=(), tags=(), cost_level=None, reviewed=True, source=None, items=tuple(parts),
        totals=totals(calc, CORE),
    )  # fmt: skip


def personal_rules(meal: Candidate, pool: list[Candidate], ctx: Context) -> tuple[str | None, str | None]:
    """(status, message) when a mandatory dietary rule stops the meal. These are never relaxed for a dietitian."""
    unusable = PreferenceRules(get_dri()).unusable_rules(ctx, pool)
    if unusable:
        return "NEEDS_INFORMATION", f'The app cannot apply the rule "{", ".join(unusable)}", so no meal is cleared.'
    written = ctx.snapshot.get("preferences", {}).get("dietary_rule", [])
    rules = {r: p for r in written if (p := dietary.parse(r, pool)) is not None}
    broken = dietary.violation(meal, rules)
    return ("WITHHELD", broken) if broken else (None, None)


async def check_revision(
    db: AsyncSession, rec: Recommendation, name: str, items: list[RevisedItem]
) -> tuple[dict[str, Any], uuid.UUID]:
    """Run every check on the revised meal. Ends with the twin row locked, so the result fits the current version."""
    pool = await CataloguePlanner().candidates(db)
    meal = await build_candidate(db, name, items, pool)
    evidence = KnowledgeEvidence(get_kg())
    checker = RuleSafetyChecker(evidence, get_dri())
    request = {"local_date": (rec.model_config_used or {})["request"]["local_date"]}
    for _ in range(MAX_RECHECKS + 1):
        ctx = await load_context(db, rec.user_id, request)
        run, verdict = await asyncio.to_thread(checker.validate, meal, ctx)
        guard = await TwinVersionGuard().check(db, ctx)
        if guard.result == "PASSED":
            break
    else:
        raise ApiError(409, "record_changing", "The person's record kept changing during the check. Try again.")
    rule_status, message = personal_rules(meal, pool, ctx)
    status = rule_status if verdict == "RELEASED" and rule_status else verdict
    disliked = dislike_hit(meal, ctx.snapshot)
    result = {
        "status": status,
        "message": message,
        "note": f"You listed {disliked} as a food you do not like." if disliked else None,
        "meal": {
            "name": meal.name,
            "items": [
                {
                    "food_id": str(i.food_id),
                    "name": i.name,
                    "grams": float(i.grams),
                    "fdc_id": i.fdc_id,
                    "food_name": i.fdc_name,
                }
                for i in meal.items
            ],
            "totals": totals_out(meal),
        },
        "checks": [c.as_dict() for c in [*run.checks, guard]],
        "twin_version": ctx.version,
        "local_date": request["local_date"],
        "safety_engine": ENGINE_VERSION,
        "knowledge_graph": evidence.version,
    }
    return result, ctx.state_id


async def review_of(db: AsyncSession, recommendation_id: uuid.UUID) -> ProfessionalReview | None:
    row: ProfessionalReview | None = await db.scalar(
        select(ProfessionalReview).where(ProfessionalReview.recommendation_id == recommendation_id)
    )
    return row


def may_try_again(review: ProfessionalReview, dietitian_id: uuid.UUID) -> bool:
    """A revision the checks stopped is not the last word: the same dietitian can correct it."""
    stopped = review.decision == "revise" and (review.revision or {}).get("status") != "RELEASED"
    return stopped and review.dietitian_id == dietitian_id


async def outdated_reason(db: AsyncSession, review: ProfessionalReview, user_id: uuid.UUID) -> str | None:
    """A cleared revision rests on one twin version. If allergies, medicines and so on changed since, say so (FR39)."""
    if review.revision_state_id is None or (review.revision or {}).get("status") != "RELEASED":
        return None
    used = await db.get(TwinState, review.revision_state_id)
    current = await latest_state(db, (await get_twin(db, user_id)).twin_id)
    if used is None or current is None:
        return None
    parts = changed_parts(used.snapshot, current.snapshot)
    return f"This changed after the revision was checked: {', '.join(parts)}." if parts else None
