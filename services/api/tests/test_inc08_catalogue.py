"""INC-08 (P8A): the international catalogue. Allergens, diet tags and nutrition facts of every recipe.

The allergen expectation is written from the USDA name of each food, not from the catalogue, so a forgotten `contains`
fails here instead of reaching a person with that allergy.
"""

import csv
import uuid
from decimal import Decimal

import pytest

from app.analyzer.mapping import allergy_flags
from app.catalogue.files import CatalogueEntry, read_meals
from app.core.config import REPO_ROOT
from app.kg.bridge import get_allergens, get_kg
from app.meals.allergy import allergens_in_name
from app.recommend.dietary import RULES, breaks
from app.recommend.interfaces import CandidateItem
from app.safety.evaluate import allergen_groups, expected_allergens

SUBSET = REPO_ROOT / "data" / "fdc" / "subset"
ENTRIES: list[CatalogueEntry] = read_meals()[0]
INGREDIENTS = {(i.fdc_id, i.kg, tuple(i.contains)): i for e in ENTRIES for i in e.ingredients}


def _subset(name: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted(SUBSET.glob(f"*/{name}")):
        with path.open(newline="", encoding="utf-8") as fh:
            rows += csv.DictReader(fh)
    return rows


FOODS = {r["fdc_id"]: r for r in _subset("food.csv")}
CATEGORIES = {r["id"]: r["description"] for r in _subset("food_category.csv")}


def test_every_allergen_of_every_ingredient_is_flagged() -> None:
    kg = get_kg()
    groups = sorted(allergen_groups().values())
    foods = list(INGREDIENTS.values())
    asked = [{"predicted_name": i.kg, "contains_kg": i.contains, "contains": i.contains} for i in foods]
    flags = {}
    for start in range(0, len(asked), 30):  # the graph takes 30 foods at a time
        flags |= {start + n: f for n, f in allergy_flags(kg, asked[start : start + 30], groups).items()}
    missing, extra = [], []
    for n, i in enumerate(foods):
        got = {f["allergen_id"] for f in flags.get(n, [])}
        want = expected_allergens(i.fdc_id)
        missing += [f"{i.name} ({FOODS[str(i.fdc_id)]['description']}): {g}" for g in want - got]
        extra += [f"{i.name} ({FOODS[str(i.fdc_id)]['description']}): {g}" for g in got - want]
    assert missing == [], "an allergy would not be noticed"
    # Miso's USDA record does not name its grain; some miso is made with barley or wheat, so the question is asked
    assert [x for x in extra if not x.startswith("Miso ")] == [], "flagged without a reason"


def _item(name: str, fdc_id: int, contains: list[str] | None = None) -> CandidateItem:
    food = FOODS[str(fdc_id)]
    return CandidateItem(
        name, Decimal(100), uuid.uuid4(), str(fdc_id), food["description"],
        CATEGORIES.get(food["food_category_id"]), None, None, tuple((c, c) for c in contains or []),
    )  # fmt: skip


@pytest.mark.parametrize("rule", ["vegetarian", "vegan"])
def test_diet_tags_agree_with_the_dietary_rules(rule: str) -> None:
    """A person with the rule must be offered exactly the meals the list calls vegetarian or vegan."""
    tagged = {e.id for e in ENTRIES if rule in e.tags}
    fits = {
        e.id
        for e in ENTRIES
        if not any(breaks(_item(i.name, i.fdc_id, i.contains), RULES[rule]) for i in e.ingredients)
    }
    assert fits == tagged


def test_no_pork_and_no_alcohol() -> None:
    for e in ENTRIES:
        assert not any(breaks(_item(i.name, i.fdc_id, i.contains), RULES["halal"]) for i in e.ingredients), e.id


def test_coconut_milk_is_not_milk_but_almond_milk_chocolate_is() -> None:
    usda = "Nuts, coconut milk, canned (liquid expressed from grated meat and water)"
    table = get_allergens()
    milk = table.match("milk")
    assert milk is not None
    assert allergens_in_name(table, usda, [milk]) == []
    assert allergens_in_name(table, "Coconut milk with whole milk", [milk]) == [milk]
    assert allergens_in_name(table, "Candies, almond milk chocolate", [milk]) == [milk]
    assert not breaks(_item("Coconut milk", 170173), RULES["vegan"])


def test_calories_fit_the_meal() -> None:
    """A wrong unit or a wrong record shows up as an impossible meal."""
    kcal = {r["fdc_id"]: float(r["amount"]) for r in _subset("food_nutrient.csv") if r["nutrient_id"] == "1008"}
    for e in ENTRIES:
        if e.fixture:
            continue
        total = sum(i.grams * kcal[str(i.fdc_id)] / 100 for i in e.ingredients)
        low = 100 if "snack" in e.meal_types or "breakfast" in e.meal_types else 200
        assert low <= total <= 900, f"{e.id}: {total:.0f} kcal"


def test_there_is_a_choice_for_the_common_needs() -> None:
    """Main meals left for each diet and after each single allergy; below this the app would keep repeating itself."""
    mains = [e for e in ENTRIES if {"lunch", "dinner"} & set(e.meal_types) and not e.fixture]
    assert sum("vegan" in e.tags for e in mains) >= 20
    assert sum("vegetarian" in e.tags for e in mains) >= 35
    for word, group in allergen_groups().items():
        left = [e for e in mains if all(group not in expected_allergens(i.fdc_id) for i in e.ingredients)]
        assert len(left) >= 30, word
