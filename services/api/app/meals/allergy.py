"""The allergy question before a meal is saved (R9, R10; INC-08). Used by typed meals, corrections and photo meals.

A typed food is an FDC record, whose name ("Bread, pita, white, enriched") the knowledge graph usually does not know.
So each food is checked three ways: the graph entities the reviewed catalogue links to that FDC record, the parts of
its FDC name that the graph resolves exactly, and allergen words in the name ("Peanut butter, smooth style").

A match only ever asks the user to confirm. No match never clears a food: it is listed as "not checked". Whenever the
user has an allergy on file, saving needs `allergy_confirmed: true`; otherwise it ends in 409 with the question.
"""

import asyncio
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.mapping import allergy_flags
from app.common.errors import ApiError
from app.db.models import Allergy, CatalogueMeal, Food
from app.kg.bridge import AllergenTable, get_allergens, get_kg
from app.profile.router import health_profile
from app.safety.signature import mentions, without_plant_milk

CODE = "allergy_confirmation_needed"
CONFIRMED = "allergy question answered"  # added to the twin version's reason, so the answer can be traced (NFR11)


@dataclass(frozen=True)
class ToCheck:
    """One food about to be saved. `contains_kg` are graph ids or names, `contains` the words shown for each."""

    label: str
    contains_kg: list[str] = field(default_factory=list)
    contains: list[str] = field(default_factory=list)
    words: str = ""  # text searched for allergen words (the FDC name)


async def user_allergies(db: AsyncSession, user_id: uuid.UUID) -> tuple[str, list[str], list[str]]:
    """(declared status, KG allergen groups, the names the user wrote, including ones the graph does not cover)."""
    profile = await health_profile(db, user_id)
    rows = (
        await db.scalars(select(Allergy).where(Allergy.profile_id == profile.profile_id, Allergy.valid_to.is_(None)))
    ).all()
    return (
        profile.allergies_declared,
        sorted({a.kg_group for a in rows if a.kg_group}),
        sorted({a.allergen for a in rows}),
    )


async def catalogue_links(db: AsyncSession) -> dict[str, dict[str, str]]:
    """FDC id -> {graph id: name} of the food itself and of its declared source ingredients (pita bread -> wheat)."""
    found: dict[str, dict[str, str]] = {}
    for rows in (await db.scalars(select(CatalogueMeal.kg_ingredients))).all():
        for ing in rows or []:
            links = found.setdefault(str(ing.get("fdc_id") or ""), {})
            for c in ing.get("contains") or []:
                if c.get("id"):
                    links[c["id"]] = c.get("input") or c.get("name") or c["id"]
            if ing.get("kg_id"):
                links.setdefault(ing["kg_id"], ing.get("kg_name") or ing["kg_id"])
    return found


def name_parts(food_name: str) -> list[str]:
    """The comma-separated parts of an FDC name: "Crustaceans, shrimp, raw" -> crustaceans, shrimp, raw."""
    return list(dict.fromkeys(p.strip().lower() for p in food_name.split(",") if p.strip()))


def allergens_in_name(table: AllergenTable, text: str, groups: list[str]) -> list[str]:
    """The user's allergen groups named by a word or a pair of words in the text."""
    words = re.findall(r"[^\W\d_]+", without_plant_milk(text).lower())
    terms = words + [" ".join(pair) for pair in zip(words, words[1:], strict=False)]
    return sorted({g for t in terms if (g := table.match(t)) in groups and g is not None})


def typed_food(food: Food, links: dict[str, dict[str, str]]) -> ToCheck:
    known = links.get(food.source_id, {})
    parts = name_parts(food.food_name)
    return ToCheck(food.food_name, [*known, *parts], [*known.values(), *parts], food.food_name)


async def _matches(foods: list[ToCheck], groups: list[str], own_words: list[str]) -> dict[int, set[str]]:
    """Index of each food that may contain an allergen -> the names shown. `own_words` are the allergies as the user
    wrote them, so "shrimp", which is not a group the graph knows, is still found in "Crustaceans, shrimp"."""
    kg, table = get_kg(), get_allergens()
    candidates: list[dict[str, Any]] = [
        {"predicted_name": f.label, "contains_kg": f.contains_kg, "contains": f.contains} for f in foods
    ]
    flags = await asyncio.to_thread(allergy_flags, kg, candidates, groups) if groups and kg.ok else {}
    hits: dict[int, set[str]] = {}
    for i, f in enumerate(foods):
        ids = {x["allergen_id"] for x in flags.get(i, [])} | set(allergens_in_name(table, f.words, groups))
        names = {table.groups.get(g, g) for g in ids}
        names |= {w for w in own_words if table.match(w) is None and mentions(w, [f.words])}
        if names:
            hits[i] = names
    return hits


async def refuse_new_allergen(db: AsyncSession, user_id: uuid.UUID, food_ids: set[uuid.UUID]) -> None:
    """For "I ate this" on a suggestion that is out of date: it was checked against the allergies of that moment, and
    one may have been added since. That form has no allergy question, so the user is sent to the one that has."""
    _, groups, allergens = await user_allergies(db, user_id)
    if not allergens:
        return
    advice = "If you did eat it, choose not to add it here and enter it in the Log, where the foods are checked first."
    uncovered = [a for a in allergens if get_allergens().match(a) is None]
    links = await catalogue_links(db)
    foods = [typed_food(f, links) for f in (await db.scalars(select(Food).where(Food.food_id.in_(food_ids)))).all()]
    if hits := await _matches(foods, groups, allergens):
        found = "; ".join(f"{foods[i].label} ({', '.join(sorted(names))})" for i, names in hits.items())
        text = f"You have an allergy on file, and this meal may contain it: {found}. "
    elif uncovered:  # no suggestion is ever released with such an allergy, so it was added later
        text = f"This meal was not checked for {', '.join(uncovered)}. "
    else:
        return
    raise ApiError(409, "allergen_in_meal", text + advice, "add_to_log")


async def require_confirmation(db: AsyncSession, user_id: uuid.UUID, foods: list[ToCheck], confirmed: bool) -> bool:
    """Raise 409 with the question when the user has an allergy and has not answered it for these foods.

    Returns True when the question applied and was answered.
    """
    if not foods:
        return False
    _, groups, allergens = await user_allergies(db, user_id)
    if not allergens:
        return False
    if confirmed:
        return True
    hits = await _matches(foods, groups, allergens)
    message = ""
    if hits:
        found = "; ".join(f"{foods[i].label} ({', '.join(sorted(names))})" for i, names in hits.items())
        message = f"You have an allergy on file, and these foods may contain it: {found}. "
    rest = "; ".join(f.label for i, f in enumerate(foods) if i not in hits)
    if rest:
        message += f"Not checked for {', '.join(allergens)}: {rest}. "
    raise ApiError(409, CODE, message + "Have you checked that this is what you ate?")
