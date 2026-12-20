"""Load data/catalogue into PostgreSQL, refusing anything that does not resolve.

Usage (from services/api, with the .env loaded and FDC loaded first):
    uv run python -m app.catalogue.loader            # load meals.yaml and food_aliases.csv, print the report
    uv run python -m app.catalogue.loader --strict   # same, but exit 1 if any meal or alias was rejected (CI)

A meal is loaded only if every ingredient's FDC id exists in `food` and every KG name (and each `contains` name)
resolves to exactly one knowledge-graph entity. Otherwise the meal is rejected and the report says why; nothing is
guessed. Loading is an upsert by the meal's id (slug), so catalogue_meal_ids stay stable for recommendations.
A meal that the file no longer lists is retired: its row stays, because earlier suggestions and logged meals point to
it, but it is never suggested or listed again. Putting it back in the file brings it back.
"""

import argparse
import asyncio
import sys
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.files import ALIASES_FILE, MEALS_FILE, CatalogueEntry, Problem, read_aliases, read_meals
from app.db.models import CatalogueMeal, CatalogueMealItem, Food, FoodAlias
from app.kg.bridge import KnowledgeGraph
from app.nutrition.names import normalize_name


@dataclass
class Report:
    loaded: list[str] = field(default_factory=list)
    rejected: list[Problem] = field(default_factory=list)
    aliases_loaded: int = 0
    aliases_rejected: list[str] = field(default_factory=list)
    not_in_file: list[str] = field(default_factory=list)  # in the database, no longer in the file: retired

    def text(self) -> str:
        lines = [f"Meals loaded: {len(self.loaded)}", f"Meals rejected: {len(self.rejected)}"]
        for p in self.rejected:
            lines.append(f"  - {p.meal}")
            lines += [f"      {r}" for r in p.reasons]
        lines.append(f"Aliases loaded: {self.aliases_loaded}; rejected: {len(self.aliases_rejected)}")
        lines += [f"  - {a}" for a in self.aliases_rejected]
        if self.not_in_file:
            lines.append(f"Retired (kept for the history, never suggested): {', '.join(self.not_in_file)}")
        return "\n".join(lines)


async def _food_ids(db: AsyncSession, fdc_ids: set[str]) -> dict[str, uuid.UUID]:
    rows = await db.execute(select(Food.source_id, Food.food_id).where(Food.source_id.in_(fdc_ids)))
    return {s: f for s, f in rows.all()}


def _resolve(kg: KnowledgeGraph | None, name: str, cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if name not in cache:
        if kg is None or not kg.ok:
            cache[name] = {"status": "KG_UNAVAILABLE"}
        else:
            cache[name] = kg.resolve_food(name)
    return cache[name]


def _kg_reason(where: str, name: str, res: dict[str, Any]) -> str:
    status = res.get("status")
    if status == "AMBIGUOUS_ENTITY":
        ids = ", ".join(f"{c['id']} ({c['name']})" for c in res.get("candidates", []))
        return f"{where}: KG name '{name}' is ambiguous; use one of the ids: {ids}"
    if status == "KG_UNAVAILABLE":
        return f"{where}: knowledge graph unavailable, '{name}' cannot be checked"
    return f"{where}: KG name '{name}' does not resolve to any graph entity"


def validate(
    entry: CatalogueEntry, foods: dict[str, uuid.UUID], kg: KnowledgeGraph | None, cache: dict[str, dict[str, Any]]
) -> tuple[list[str], list[dict[str, Any]]]:
    reasons: list[str] = []
    resolved: list[dict[str, Any]] = []
    for n, ing in enumerate(entry.ingredients, start=1):
        where = f"ingredient {n} '{ing.name}'"
        if str(ing.fdc_id) not in foods:
            reasons.append(f"{where}: FDC id {ing.fdc_id} is not in the loaded FoodData Central data")
        main = _resolve(kg, ing.kg, cache)
        if main.get("status") != "RESOLVED":
            reasons.append(_kg_reason(where, ing.kg, main))
        contains = []
        for c in ing.contains:
            res = _resolve(kg, c, cache)
            if res.get("status") != "RESOLVED":
                reasons.append(_kg_reason(f"{where} (contains)", c, res))
            else:
                contains.append({"input": c, "id": res["entity"]["id"], "name": res["entity"]["name"]})
        if main.get("status") == "RESOLVED":
            resolved.append(
                {
                    "ingredient": ing.name,
                    "kg_input": ing.kg,
                    "kg_id": main["entity"]["id"],
                    "kg_name": main["entity"]["name"],
                    "contains": contains,
                    "fdc_id": ing.fdc_id,
                    "grams": ing.grams,
                    "note": ing.note,
                }
            )
    return reasons, resolved


async def load_aliases(db: AsyncSession, report: Report, path: Path = ALIASES_FILE) -> None:
    rows = read_aliases(path)
    foods = await _food_ids(db, {str(r.fdc_id) for r in rows})
    await db.execute(delete(FoodAlias))
    for r in rows:
        food_id = foods.get(str(r.fdc_id))
        if food_id is None:
            report.aliases_rejected.append(f"{r.alias}: FDC id {r.fdc_id} is not loaded")
            continue
        db.add(
            FoodAlias(
                alias_id=uuid.uuid4(),
                food_id=food_id,
                alias=r.alias,
                alias_key=normalize_name(r.alias),
                language=r.language,
                curator=r.curator,
                source=r.source,
            )
        )
        report.aliases_loaded += 1
    await db.flush()


async def load_meals(
    db: AsyncSession, kg: KnowledgeGraph | None, report: Report, path: Path = MEALS_FILE, *, retire: bool = False
) -> None:
    entries, problems = read_meals(path)
    report.rejected += problems
    foods = await _food_ids(db, {str(i.fdc_id) for e in entries for i in e.ingredients})
    cache: dict[str, dict[str, Any]] = {}
    for entry in entries:
        reasons, resolved = validate(entry, foods, kg, cache)
        if reasons:
            report.rejected.append(Problem(meal=entry.id, reasons=reasons))
            continue
        meal = await db.scalar(select(CatalogueMeal).where(CatalogueMeal.slug == entry.id))
        if meal is None:
            meal = CatalogueMeal(catalogue_meal_id=uuid.uuid4(), slug=entry.id)
            db.add(meal)
        meal.name = entry.name
        meal.cuisine = entry.cuisine
        meal.curator = entry.curator
        meal.source = entry.source
        meal.reviewed = entry.reviewed
        meal.fixture = entry.fixture
        meal.kg_ingredients = resolved
        meal.tags = {
            "meal_types": entry.meal_types,
            "tags": entry.tags,
            "cost_level": entry.cost_level,
            "name_ar": entry.name_ar,
        }
        await db.flush()
        await db.execute(delete(CatalogueMealItem).where(CatalogueMealItem.catalogue_meal_id == meal.catalogue_meal_id))
        for seq, (ing, res) in enumerate(zip(entry.ingredients, resolved, strict=True)):
            grams = Decimal(str(ing.grams))
            db.add(
                CatalogueMealItem(
                    catalogue_item_id=uuid.uuid4(),
                    catalogue_meal_id=meal.catalogue_meal_id,
                    food_id=foods[str(ing.fdc_id)],
                    quantity=grams,
                    unit_grams=grams,
                    ingredient_name=ing.name,
                    kg_entity_id=res["kg_id"],
                    seq=seq,
                )
            )
        report.loaded.append(entry.id)
    listed = {e.id for e in entries} | {p.meal for p in problems}
    if retire:
        for meal in (await db.scalars(select(CatalogueMeal).where(CatalogueMeal.slug.is_not(None)))).all():
            if meal.slug and meal.slug not in listed:
                meal.tags = {**(meal.tags or {}), "retired": True}
                report.not_in_file.append(meal.slug)
        report.not_in_file.sort()
    await db.flush()


async def load_all(
    db: AsyncSession, kg: KnowledgeGraph | None, meals: Path = MEALS_FILE, aliases: Path = ALIASES_FILE
) -> Report:
    report = Report()
    await load_aliases(db, report, aliases)
    await load_meals(db, kg, report, meals, retire=True)
    return report


async def _main(args: argparse.Namespace) -> int:
    from app.db.session import dispose_engine, session_factory
    from app.kg.bridge import get_kg

    kg = get_kg()
    async with session_factory()() as db, db.begin():
        report = await load_all(db, kg, Path(args.file))
    await dispose_engine()
    print(report.text())
    return 1 if args.strict and (report.rejected or report.aliases_rejected) else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", default=str(MEALS_FILE))
    parser.add_argument("--strict", action="store_true")
    sys.exit(asyncio.run(_main(parser.parse_args())))


if __name__ == "__main__":
    main()
