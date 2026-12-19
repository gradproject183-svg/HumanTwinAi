"""INC-06: the three models on their own. The weight model is checked day by day against the R package `bw`."""

import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.core.config import get_settings
from app.safety.dri import get_dri
from app.simulation import day_effect, glycemic, population, weight_effect
from app.simulation.hall_adult import OutOfRange, simulate

DATA = Path(__file__).parent / "data" / "hall_bw"
TODAY = date(2026, 12, 19)


def _people() -> list[dict[str, str]]:
    with (DATA / "people.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def _reference() -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = defaultdict(list)
    with (DATA / "trajectories.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            out[r["id"]].append(r)
    return out


REFERENCE = _reference()


@pytest.mark.parametrize("p", _people(), ids=lambda p: f"person{p['id']}")
def test_weight_model_matches_the_r_package(p: dict[str, str]) -> None:
    line = simulate(
        weight_kg=float(p["bw"]), height_m=float(p["ht"]), age=float(p["age"]), sex=p["sex"], pal=float(p["PAL"]),
        change_kcal=float(p["dEI"]), change_sodium_mg=float(p["dNA"]), carb_share=float(p["pcarb"]),
        intake_kcal=float(p["EI"]) if p["EI"] else None, days=365,
    )  # fmt: skip
    rows = REFERENCE[p["id"]]
    assert len(line) == len(rows) == 366
    for day, ref in zip(line, rows, strict=True):
        assert day.weight == pytest.approx(float(ref["weight"]), abs=0.0001)
        assert day.fat == pytest.approx(float(ref["fat"]), abs=0.0001)
        assert day.lean == pytest.approx(float(ref["lean"]), abs=0.0001)
        assert day.weight == pytest.approx(float(ref["weight_released"]), abs=0.1)  # spec: within 0.1 kg of bw 1.0.0


def test_no_change_keeps_the_weight_and_an_impossible_body_is_refused() -> None:
    line = simulate(weight_kg=70, height_m=1.75, age=30, sex="male", pal=1.6, change_kcal=0, days=84)
    assert all(abs(d.weight - 70) < 0.01 for d in line)
    with pytest.raises(OutOfRange):
        simulate(weight_kg=25, height_m=1.95, age=60, sex="male", pal=1.6, change_kcal=0, days=84)


def _weight_input(**more: Any) -> dict[str, Any]:
    body = {"age": 30, "sex": "male", "height_cm": 175, "weight_kg": 70}
    return {"person": body, "pal": 1.6, "energy_kcal": 2755, "swap_kcal": -300, "days": 84} | more


def test_weight_run_is_repeatable_and_its_band_holds_the_middle_line() -> None:
    out = weight_effect.run(_weight_input())
    assert out == weight_effect.run(_weight_input())
    assert [o["times_per_week"] for o in out["options"]] == list(range(1, 8))
    for o in out["options"]:
        line = o["line"]
        assert len(line["mid"]) == 85
        assert all(lo <= m <= hi for lo, m, hi in zip(line["low"], line["mid"], line["high"], strict=True))
        for d in o["difference"]:
            assert d["low"] <= d["kg"] <= d["high"] < 0  # less energy never shows a gain against keeping the pattern
    ends = [o["difference"][-1]["kg"] for o in out["options"]]
    assert ends == sorted(ends, reverse=True)  # more swaps, more change


def test_equal_energy_means_no_difference_and_the_middle_is_the_plain_model() -> None:
    out = weight_effect.run(_weight_input(swap_kcal=0))
    assert all(d["kg"] == d["low"] == d["high"] == 0 for o in out["options"] for d in o["difference"])
    plain = simulate(weight_kg=70, height_m=1.75, age=30, sex="male", pal=1.6, change_kcal=-300, intake_kcal=2755,
                     need_kcal=2755, days=84)  # fmt: skip
    assert weight_effect.run(_weight_input())["options"][6]["line"]["mid"][84] == round(plain[84].weight, 2)


def _baseline(**more: Any) -> dict[str, Any]:
    table = weight_effect.pal_values(get_settings().science_data_dir)
    args: dict[str, Any] = {"age": 30, "sex": "female", "height_cm": 165, "weight_kg": 63, "levels": [],
                            "recorded_kcal": [], "pal_table": table, "dri": get_dri()}  # fmt: skip
    return weight_effect.baseline(**(args | more))


def test_baseline_says_where_it_came_from() -> None:
    assumed = _baseline()
    assert (assumed["pal"], assumed["pal_source"], assumed["energy_source"]) == (1.6, "assumed", "eer")
    assert "assumed" in assumed["pal_text"]
    recorded = _baseline(levels=["active", "active"], recorded_kcal=[2300.0] * 7)
    assert recorded["pal_source"] == "recorded" and recorded["energy_source"] == "recorded"
    assert recorded["energy_kcal"] == 2300
    few = _baseline(recorded_kcal=[2300.0] * 6)
    assert few["energy_source"] == "eer" and "7 of the last 14" in few["energy_text"]
    partly_logged = _baseline(recorded_kcal=[900.0] * 10)
    assert partly_logged["energy_source"] == "eer" and "not used" in partly_logged["energy_text"]
    assert _baseline(age=18)["energy_source"] == "model"  # the official equations start at 19


def test_measured_weights_are_compared_with_the_forecast() -> None:
    line = {"mid": [70.0, 69.9, 69.8], "low": [70.0, 69.0, 69.0], "high": [70.0, 70.5, 70.5]}
    assert weight_effect.against_measurements(line, [(1, 69.5), (2, 71.0), (9, 60.0)]) == {
        "count": 2, "mean_absolute_error_kg": 0.8, "inside_band": 1,
    }  # fmt: skip
    assert weight_effect.against_measurements(line, [])["mean_absolute_error_kg"] is None


def snapshot(**person: Any) -> dict[str, Any]:
    base = {"date_of_birth": "1996-05-01", "sex": "female", "height_cm": 165, "weight_kg": 62, "pregnancy": "no"}
    return {
        "person": {k: v for k, v in (base | person).items() if v is not None},
        "conditions": {"declared": "none", "items": []},
    }


@pytest.mark.parametrize(
    ("person", "code"),
    [
        ({"date_of_birth": "2010-01-01"}, "under_18"),
        ({"date_of_birth": "2008-12-20"}, "under_18"),  # 18 tomorrow
        ({"pregnancy": "pregnant"}, "pregnant"),
        ({"pregnancy": "breastfeeding"}, "breastfeeding"),
        ({"pregnancy": "unknown"}, "pregnancy_unknown"),
        ({"pregnancy": None}, "pregnancy_unknown"),
        ({"sex": "other"}, "sex_not_covered"),
        ({"sex": None}, "sex_missing"),
        ({"date_of_birth": None}, "age_missing"),
        ({"height_cm": None}, "height_missing"),
        ({"weight_kg": None}, "weight_missing"),
    ],
)
def test_weight_model_is_refused_with_a_reason(person: dict[str, Any], code: str) -> None:
    reasons, _ = population.weight_model(snapshot(**person), TODAY)
    assert code in [r["code"] for r in reasons]
    assert all(r["text"] for r in reasons)


def test_weight_model_runs_with_cautions() -> None:
    assert population.weight_model(snapshot(), TODAY) == ([], [])
    assert population.weight_model(snapshot(date_of_birth="2008-12-19"), TODAY)[0] == []  # 18 today
    man = population.weight_model(snapshot(sex="male", pregnancy="unknown"), TODAY)
    assert man == ([], [])  # not asked of men
    thin = population.weight_model(snapshot(weight_kg=45), TODAY)[1]
    large = population.weight_model(snapshot(weight_kg=115), TODAY)[1]
    assert [n["code"] for n in thin] == [n["code"] for n in large] == ["bmi"]
    ill = snapshot() | {"conditions": {"declared": "listed", "items": ["Type 2 diabetes"]}}
    assert [n["code"] for n in population.weight_model(ill, TODAY)[1]] == ["conditions"]
    eating = snapshot() | {"conditions": {"declared": "listed", "items": ["Anorexia nervosa"]}}
    assert population.weight_model(eating, TODAY)[0][0]["code"] == "eating_disorder"


# ---- glycemic load --------------------------------------------------------------------------------------------

GI = glycemic.gi_values(get_settings().science_data_dir)


def food(name: str, grams: str, carbs: str | None, fibre: str | None, gi: dict[str, Any] | None) -> dict[str, Any]:
    return {"name": name, "grams": grams, "carbohydrate_100g": carbs, "fibre_100g": fibre, "gi": gi}


def test_published_gi_values_are_within_their_tested_range() -> None:
    assert len(GI) == 24
    assert all(v["low"] <= v["gi"] <= v["high"] and v["item"] and v["rows"] for v in GI.values())


def test_glycemic_load_by_hand() -> None:
    tested = {"gi": 62, "low": 50, "high": 70}
    meal = glycemic.meal_load([food("Rice", "200", "28", "0.4", tested)])
    assert meal["foods"][0]["available_carbs_g"] == 55.2  # (28 - 0.4) x 2
    assert (meal["load"], meal["low"], meal["high"], meal["band"]) == (34.2, 27.6, 38.6, "high")  # 62 x 55.2 / 100


def test_unknown_gi_stays_unknown_and_is_never_zero() -> None:
    tested = {"gi": 62, "low": 50, "high": 70}
    meal = glycemic.meal_load([food("Rice", "100", "28", "0.4", tested), food("Falafel", "100", "32", "5", None)])
    assert meal["complete"] is False and meal["band"] is None and meal["unknown_foods"] == ["Falafel"]
    assert meal["foods"][1]["load"] is None and "no tested" in meal["foods"][1]["why_unknown"]
    assert meal["unknown_carbs_g"] == 27.0
    no_fibre = glycemic.meal_load([food("Rice", "100", "28", None, tested)])
    assert no_fibre["load"] is None and no_fibre["unknown_carbs_g"] is None
    salad = glycemic.meal_load([food("Olive oil", "10", "0", "0", None), food("Tomato", "100", "4", "1", None)])
    assert salad["load"] is None and salad["unknown_carbs_g"] == 3.0  # not "at least 0"
    assert glycemic.meal_load([food("Egg", "100", "0", None, None)])["load"] == 0  # no carbohydrate, so no load


def test_the_larger_load_is_named_only_without_doubt() -> None:
    narrow, wide = {"gi": 60, "low": 58, "high": 62}, {"gi": 50, "low": 30, "high": 75}
    big, small = [food("A", "100", "50", "0", narrow)], [food("B", "100", "10", "0", narrow)]
    assert glycemic.run({"a": big, "b": small})["bigger"] == "a"
    assert glycemic.run({"a": small, "b": big})["bigger"] == "b"
    assert glycemic.run({"a": big, "b": [food("C", "100", "50", "0", wide)]})["bigger"] == "unclear"
    assert glycemic.run({"a": big, "b": [*small, food("D", "100", "40", "0", None)]})["bigger"] == "unclear"


@pytest.mark.parametrize(("load", "band"), [(10, "low"), (10.4, "low"), (11, "medium"), (19.4, "medium"), (20, "high")])
def test_load_cut_offs(load: float, band: str) -> None:
    assert glycemic.band(load) == band


# ---- day effect -----------------------------------------------------------------------------------------------


def row(name: str, grams: str, **per_100g: str) -> dict[str, Any]:
    return {"name": name, "grams": grams, "per_100g": per_100g}


def test_day_effect_adds_up_exactly() -> None:
    full = {"protein": "10", "fat": "10", "carbohydrate": "20", "fibre": "2"}
    inputs = {
        "day": [row("Lunch", "150", energy_kcal="200", sodium="100", **full)], "other_meals": 1,
        "a": [row("A", "100", energy_kcal="300", sodium="2100", **full)],
        "b": [row("B", "50", energy_kcal="300", **full)],
        "references": [
            {"nutrient": "sodium", "kind": "CDRR", "lower": None, "upper": 2200, "unit": "mg", "source": {}},
            {"nutrient": "energy_kcal", "kind": "EER", "lower": 500, "upper": 900, "unit": "kcal", "source": {}},
            {"nutrient": "fat", "kind": "AMDR", "lower": 20, "upper": 35, "unit": "% of energy", "source": {}},
        ],
    }  # fmt: skip
    out = day_effect.run(inputs)
    energy = next(t for t in out["totals"] if t["key"] == "energy_kcal")
    assert (energy["a"]["value"], energy["b"]["value"]) == (600, 450)  # 150 g x 2 + 300, and + 50 g x 3
    assert (energy["meal_a"]["value"], energy["meal_b"]["value"]) == (300, 150)
    sodium, kcal, fat = out["compared"]
    assert (sodium["a"]["value"], sodium["a"]["status"]) == (2250, "above")
    assert (sodium["b"]["value"], sodium["b"]["status"], sodium["b"]["complete"]) == (150, "unknown", False)
    assert (kcal["a"]["status"], kcal["b"]["status"]) == ("within", "below")
    assert fat["a"]["value"] == round(100 * 25 * 9 / (25 * 4 + 25 * 9 + 50 * 4), 1)
    assert out == day_effect.run(inputs)


def test_a_known_part_over_the_limit_counts_even_if_a_food_is_unknown() -> None:
    refs = [{"nutrient": "sodium", "kind": "CDRR", "lower": None, "upper": 2300, "unit": "mg", "source": {}}]
    out = day_effect.run(
        {"day": [row("Soup", "100", sodium="2400"), row("Unknown", "50")], "other_meals": 1, "a": [row("A", "100")],
         "b": [row("B", "100")], "references": refs}
    )  # fmt: skip
    assert out["compared"][0]["a"] == {"value": 2400.0, "complete": False, "status": "above"}


def test_references_are_not_shown_in_pregnancy_or_without_age() -> None:
    refs, note = day_effect.references(snapshot(), TODAY, get_dri())
    assert {r["nutrient"] for r in refs} == {"energy_kcal", "carbohydrate", "fat", "protein", "fibre", "sodium"}
    assert note is None and all(r["source"] for r in refs)
    for person in ({"pregnancy": "pregnant"}, {"pregnancy": "breastfeeding"}, {"date_of_birth": None}):
        refs, note = day_effect.references(snapshot(**person), TODAY, get_dri())
        assert refs == [] and note


def test_stored_input_keeps_unknown_nutrients_out() -> None:
    from app.nutrition.calculator import Item

    stored = day_effect.as_input([Item("Bread", Decimal("30"), {"energy_kcal": Decimal("250")})])
    assert stored == [{"name": "Bread", "grams": "30", "per_100g": {"energy_kcal": "250"}}]
