"""INC-08 (P8A): every recipe's salt follows from a written source, and sweet or already salty meals get none."""

import pytest

from app.catalogue import salt
from app.catalogue.files import read_meals

ENTRIES = {e.id: e for e in read_meals()[0]}


def test_every_unreviewed_recipe_has_the_salt_its_plan_gives() -> None:
    assert salt.problems() == []


def test_the_report_is_up_to_date() -> None:
    assert salt.REPORT.read_text(encoding="utf-8") == salt.report()


def test_hand_calculations() -> None:
    # bamya 350 g at 400 mg/100 g = 1400, minus 77.2 - 1.5 (rice) already there = 1324.3 to add
    # rice 150 g at 382 = 573 - 1.5 = 571.5; (1324.3 + 571.5) / 387.58 mg per g = 4.89 g
    assert salt.in_recipe(ENTRIES["eg-bamya"]) == 4.9
    # ful 221 g at 494.4 = 1092.6, minus beans 10, oil 0.2, lemon 0.1, cumin 1.7 = 1080.6; / 387.58 = 2.79 g
    assert salt.in_recipe(ENTRIES["eg-ful-medames"]) == 2.8


def test_meals_without_added_salt() -> None:
    unsalted = {i for i, e in ENTRIES.items() if salt.in_recipe(e) == 0}
    for i in unsalted:
        e = ENTRIES[i]
        names = " ".join(x.name.casefold() for x in e.ingredients)
        sweet = not {"lunch", "dinner"} & set(e.meal_types)  # porridge, fruit, yogurt, smoothies
        salted_already = any(w in names for w in ("soy sauce", "miso", "feta", "mozzarella", "cheddar"))
        fixture = i == "legacy-a-chicken-salad-peanut"  # its nutrients are calculated by hand
        assert sweet or salted_already or fixture, i
    assert {"oatmeal-milk-banana", "fruit-plate", "tofu-broccoli-rice", "greek-salad-bread"} <= unsalted


def test_levels_have_a_source_and_measured_ones_a_range() -> None:
    for b in salt.read_basis().values():
        assert b.description and b.source.startswith("https://")
        if b.kind == "measured":
            assert b.low is not None and b.high is not None and b.sodium is not None
            assert b.low <= b.sodium <= b.high


@pytest.mark.parametrize("meal_id", sorted(ENTRIES))
def test_no_single_meal_is_above_the_daily_sodium_level(meal_id: str) -> None:
    """Otherwise the safety check could never suggest it, whatever else the person ate."""
    sodium = salt.sodium_per_100g()
    total = sum(i.grams * sodium[i.fdc_id] / 100 for i in ENTRIES[meal_id].ingredients)
    assert total < 2300
