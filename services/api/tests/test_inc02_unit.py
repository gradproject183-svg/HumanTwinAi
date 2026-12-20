"""INC-02 unit tests: the nutrient calculator (hypothesis), name normalisation, FDC parsing and catalogue files."""

import csv
from decimal import Decimal
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from app.catalogue.files import read_meals, read_reviews
from app.nutrition.calculator import Item, rounded, summary, totals
from app.nutrition.fdc_load import Release, parse
from app.nutrition.names import normalize_name
from app.nutrition.service import _all_words_regex

KEYS = ("energy_kcal", "protein", "fat")
grams = st.decimals(min_value=Decimal("0.1"), max_value=Decimal(2000), places=1)
value = st.decimals(min_value=Decimal(0), max_value=Decimal(900), places=3)
per_100g = st.fixed_dictionaries({}, optional={k: value for k in KEYS})
items = st.lists(st.builds(Item, label=st.text(min_size=1, max_size=8), grams=grams, per_100g=per_100g), max_size=8)


@settings(max_examples=200)
@given(items)
def test_unknown_is_never_zero(xs: list[Item]) -> None:
    t = totals(xs, KEYS)
    for k in KEYS:
        missing = [i.label for i in xs if k not in i.per_100g]
        assert t[k].missing == missing
        assert t[k].complete == (not missing)
        if all(k not in i.per_100g for i in xs):
            assert t[k].value is None  # nothing known: unknown, not 0
        else:
            assert t[k].value == sum((i.per_100g[k] * i.grams / 100 for i in xs if k in i.per_100g), Decimal(0))


@settings(max_examples=200)
@given(items, items)
def test_totals_add_up_and_order_does_not_matter(a: list[Item], b: list[Item]) -> None:
    whole, left, right = totals(a + b, KEYS), totals(a, KEYS), totals(b, KEYS)
    reverse = totals(list(reversed(a + b)), KEYS)
    for k in KEYS:
        parts = [x for x in (left[k].value, right[k].value) if x is not None]
        assert whole[k].value == (sum(parts, Decimal(0)) if parts else None)
        assert whole[k].missing == left[k].missing + right[k].missing
        assert reverse[k].value == whole[k].value and reverse[k].complete == whole[k].complete


@settings(max_examples=200)
@given(value, grams, st.integers(min_value=2, max_value=5))
def test_scaling_grams_scales_nutrients(v: Decimal, g: Decimal, n: int) -> None:
    one = totals([Item("x", g, {"protein": v})], ("protein",))["protein"].value
    many = totals([Item("x", g * n, {"protein": v})], ("protein",))["protein"].value
    assert one is not None and many is not None
    assert many == one * n


def test_rounding_is_once_half_up() -> None:
    assert rounded(Decimal("44.975")) == Decimal("45.0")
    assert rounded(Decimal("0.05")) == Decimal("0.1")
    # three items of 0.04 each: rounded once at the end (0.1), not per item (0.0 + 0.0 + 0.0)
    out = summary([Item("x", Decimal(1), {"protein": Decimal(4)})] * 3, ("protein",))
    assert out["nutrients"][0]["value"] == 0.1  # type: ignore[index]


def test_normalize_name() -> None:
    assert normalize_name("  Ta'meya ") == "tameya"
    assert normalize_name("أَرُزّ") == "ارز"  # harakat removed, alef folded
    assert normalize_name("ملوخيّة") == normalize_name("ملوخيه")  # shadda removed, ta marbuta folded
    assert normalize_name("Rice,  WHITE") == "rice white"
    assert normalize_name("whole-wheat") == "whole wheat"


def test_all_words_regex_matches_word_starts_only() -> None:
    import re

    rx = _all_words_regex("white rices")
    pg_to_py = rx.replace("\\m", "\\b")  # Postgres \m (word start) ~ Python \b for these words
    assert re.search(pg_to_py, "Rice, white, long-grain", re.I)
    assert not re.search(pg_to_py, "Licorice, white", re.I)  # "rice" inside "licorice" is not a word start
    assert _all_words_regex("") == "(?!)"


def _write(folder: Path, name: str, rows: list[dict[str, str]]) -> None:
    with (folder / name).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_fdc_parse_prefers_ids_keeps_absent_values_absent(tmp_path: Path) -> None:
    _write(tmp_path, "food.csv", [
        {"fdc_id": "1", "data_type": "foundation_food", "description": "Test food", "food_category_id": "9"},
        {"fdc_id": "2", "data_type": "sub_sample_food", "description": "A sample", "food_category_id": "9"},
    ])  # fmt: skip
    _write(tmp_path, "food_category.csv", [{"id": "9", "description": "Fats and Oils"}])
    _write(tmp_path, "nutrient.csv", [
        {"id": "2047", "unit_name": "KCAL"}, {"id": "2048", "unit_name": "KCAL"}, {"id": "1003", "unit_name": "G"},
        {"id": "1093", "unit_name": "MG"}, {"id": "1004", "unit_name": "KJ"},
    ])  # fmt: skip
    _write(tmp_path, "food_nutrient.csv", [
        {"id": "a", "fdc_id": "1", "nutrient_id": "2047", "amount": "100"},
        {"id": "b", "fdc_id": "1", "nutrient_id": "2048", "amount": "98"},
        {"id": "c", "fdc_id": "1", "nutrient_id": "1003", "amount": ""},  # blank: absent, not 0
        {"id": "d", "fdc_id": "1", "nutrient_id": "1093", "amount": "0"},  # a measured zero stays 0
        {"id": "e", "fdc_id": "1", "nutrient_id": "1004", "amount": "5"},  # wrong unit: skipped, not converted
        {"id": "f", "fdc_id": "2", "nutrient_id": "1003", "amount": "7"},  # not a food we load
    ])  # fmt: skip
    _write(tmp_path, "measure_unit.csv", [{"id": "1000", "name": "cup"}, {"id": "9999", "name": "undetermined"}])
    _write(tmp_path, "food_portion.csv", [
        {"id": "p1", "fdc_id": "1", "seq_num": "1", "amount": "1", "measure_unit_id": "1000", "modifier": "chopped",
         "portion_description": "", "gram_weight": "160"},
        {"id": "p2", "fdc_id": "1", "seq_num": "2", "amount": "2", "measure_unit_id": "9999", "modifier": "slices",
         "portion_description": "", "gram_weight": "50"},
        {"id": "p3", "fdc_id": "1", "seq_num": "3", "amount": "1", "measure_unit_id": "9999", "modifier": "",
         "portion_description": "", "gram_weight": "0"},
    ])  # fmt: skip
    parsed = parse(Release("test", folder=tmp_path))
    assert [f["source_id"] for f in parsed.foods] == ["1"]
    assert parsed.foods[0]["category"] == "Fats and Oils"
    values = {n["nutrient_name"]: (n["amount"], n["fdc_nutrient_id"]) for n in parsed.nutrients}
    assert values == {"energy_kcal": (Decimal(98), 2048), "sodium": (Decimal(0), 1093)}
    assert [(p["label"], p["gram_weight"]) for p in parsed.portions] == [
        ("1 cup chopped", Decimal(160)), ("2 slices", Decimal(50))
    ]  # fmt: skip


def test_catalogue_file_is_valid_and_large_enough() -> None:
    entries, problems = read_meals()
    assert problems == []
    assert len(entries) >= 100  # docs/plan/02: 100 to 200 meals
    ids = {e.id for e in entries}  # the dishes the scope names (docs/plan/02)
    assert {"eg-koshari", "eg-ful-medames", "eg-molokhia-chicken-rice", "eg-tameya-sandwich", "eg-mahshi-kousa",
            "eg-fatta"} <= ids  # fmt: skip
    legacy = [e for e in entries if e.id.startswith("legacy-")]
    assert len(legacy) == 4 and [e.fixture for e in legacy] == [True, False, False, False]
    approved = {r.meal_id for r in read_reviews() if r.decision == "approve"}
    assert {e.id for e in entries if e.reviewed} <= approved  # nothing is reviewed without a recorded person
