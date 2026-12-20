"""The meal catalogue as loaded (read only): for review by the team and, from INC-04, for recommendations."""

import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.auth.deps import DB, Me
from app.common.errors import ErrorBody
from app.db.models import CatalogueMeal, CatalogueMealItem
from app.nutrition.calculator import Item, summary
from app.nutrition.nutrients import CORE
from app.nutrition.schemas import TotalsOut
from app.nutrition.service import foods_by_id, per_100g

router = APIRouter(prefix="/api/v1/catalogue", tags=["catalogue"])
ERRORS: dict[int | str, dict[str, Any]] = {401: {"model": ErrorBody}}


class CatalogueItemOut(BaseModel):
    ingredient: str
    grams: float
    fdc_id: str
    food_name: str
    kg_id: str | None
    kg_name: str | None
    contains: list[str]


class CatalogueMealOut(BaseModel):
    catalogue_meal_id: uuid.UUID
    slug: str | None
    name: str
    name_ar: str | None
    cuisine: str | None
    meal_types: list[str]
    tags: list[str]
    cost_level: str | None
    curator: str | None
    source: str | None
    reviewed: bool
    fixture: bool
    items: list[CatalogueItemOut]
    totals: TotalsOut


@router.get("", response_model=list[CatalogueMealOut], responses=ERRORS)
async def list_catalogue(me: Me, db: DB) -> list[CatalogueMealOut]:
    """Every catalogue meal with its ingredients (FDC record and KG entity), curator, source and nutrients."""
    meals = (await db.scalars(select(CatalogueMeal).order_by(CatalogueMeal.name))).all()
    rows = (await db.scalars(select(CatalogueMealItem).order_by(CatalogueMealItem.seq))).all()
    by_meal: dict[uuid.UUID, list[CatalogueMealItem]] = defaultdict(list)
    for r in rows:
        by_meal[r.catalogue_meal_id].append(r)
    foods = await foods_by_id(db, [r.food_id for r in rows])
    values = await per_100g(db, foods.keys())
    out = []
    for m in meals:
        if (m.tags or {}).get("retired"):
            continue
        kg = {(x.get("ingredient"), x.get("kg_id")): x for x in (m.kg_ingredients or [])}
        items, calc = [], []
        for r in by_meal.get(m.catalogue_meal_id, []):
            food = foods[r.food_id]
            grams = r.unit_grams or Decimal(0)
            k = kg.get((r.ingredient_name, r.kg_entity_id), {})
            items.append(
                CatalogueItemOut(
                    ingredient=r.ingredient_name or food.food_name,
                    grams=float(grams),
                    fdc_id=food.source_id,
                    food_name=food.food_name,
                    kg_id=r.kg_entity_id,
                    kg_name=k.get("kg_name"),
                    contains=[c["name"] for c in k.get("contains", [])],
                )
            )
            calc.append(Item(food.food_name, grams, values.get(food.food_id, {})))
        tags = m.tags or {}
        out.append(
            CatalogueMealOut(
                catalogue_meal_id=m.catalogue_meal_id,
                slug=m.slug,
                name=m.name,
                name_ar=tags.get("name_ar"),
                cuisine=m.cuisine,
                meal_types=tags.get("meal_types", []),
                tags=tags.get("tags", []),
                cost_level=tags.get("cost_level"),
                curator=m.curator,
                source=m.source,
                reviewed=m.reviewed,
                fixture=m.fixture,
                items=items,
                totals=TotalsOut.model_validate(summary(calc, CORE)),
            )
        )
    return out
