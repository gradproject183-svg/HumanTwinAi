"""Level 1: one day's nutrients with meal A or meal B, against the Dietary Reference Intakes. Exact sums only."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from app.nutrition.calculator import Item, Total, totals
from app.nutrition.nutrients import BY_KEY, CORE
from app.safety.checks import ENERGY_PER_GRAM, PREGNANCY, energy_need
from app.safety.dri import Dri, age_on


def references(snapshot: Mapping[str, Any], day: date, dri: Dri) -> tuple[list[dict[str, Any]], str | None]:
    """The reference ranges for this person, and why some are missing. Stored with the run."""
    person = snapshot.get("person", {})
    if person.get("pregnancy") in PREGNANCY:
        return [], "The reference values on file are not for pregnancy or breastfeeding, so nothing is compared."
    age, sex = age_on(person.get("date_of_birth"), day), person.get("sex")
    if age is None:
        return [], "Your date of birth is missing, and the reference values depend on age."
    out: list[dict[str, Any]] = []

    def add(nutrient: str, kind: str, lower: float | None, upper: float | None, unit: str, source: Any) -> None:
        out.append({"nutrient": nutrient, "kind": kind, "lower": lower, "upper": upper, "unit": unit, "source": source})

    need = energy_need(snapshot, day, dri)
    if need is not None:
        add("energy_kcal", "EER", round(need[0]), round(need[1]), "kcal", need[2])
    for nutrient in ("carbohydrate", "fat", "protein"):
        if ref := dri.find(nutrient, "AMDR", age, sex):
            add(nutrient, "AMDR", ref.lower, ref.upper, "% of energy", ref.source())
    if ref := dri.find("fibre", "AI", age, sex):
        add("fibre", "AI", ref.lower, None, "g", ref.source())
    if ref := dri.find("sodium", "CDRR", age, sex):
        add("sodium", "CDRR", None, ref.upper, "mg", ref.source())
    missing = None if len(out) == 6 else "Some ranges are missing, because they need your sex, height, weight or age."
    return out, missing


def as_input(items: Sequence[Item]) -> list[dict[str, Any]]:
    return [
        {"name": i.label, "grams": str(i.grams), "per_100g": {k: str(i.per_100g[k]) for k in CORE if k in i.per_100g}}
        for i in items
    ]


def _items(rows: Sequence[Mapping[str, Any]]) -> list[Item]:
    return [Item(r["name"], Decimal(r["grams"]), {k: Decimal(v) for k, v in r["per_100g"].items()}) for r in rows]


def _shares(t: Mapping[str, Total]) -> dict[str, float] | None:
    """Percent of energy from each macronutrient (general factors 4-4-9), or None when one of them is incomplete."""
    if not all(t[k].complete and t[k].value is not None for k in ENERGY_PER_GRAM):
        return None
    kcal = {k: float(t[k].value or 0) * f for k, f in ENERGY_PER_GRAM.items()}
    whole = sum(kcal.values())
    return {k: round(100 * v / whole, 1) for k, v in kcal.items()} if whole > 0 else None


def _status(value: float | None, complete: bool, lower: float | None, upper: float | None) -> str:
    if value is None:
        return "unknown"
    if upper is not None and value > upper:
        return "above"  # also when a food is missing: the real total can only be higher
    if not complete:
        return "unknown" if lower is None or value < lower or upper is not None else "within"
    return "below" if lower is not None and value < lower else "within"


def _side(t: Mapping[str, Total], shares: dict[str, float] | None, ref: Mapping[str, Any]) -> dict[str, Any]:
    key = ref["nutrient"]
    if ref["kind"] == "AMDR":
        value, complete = (None, False) if shares is None else (shares[key], True)
    else:
        raw = t[key].value
        value, complete = (None if raw is None else round(float(raw), 1)), t[key].complete
    return {"value": value, "complete": complete, "status": _status(value, complete, ref["lower"], ref["upper"])}


def run(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """Inputs: day (other meals), a, b (food rows) and references. Everything needed is in the stored input."""
    base = _items(inputs["day"])
    meals = {side: _items(inputs[side]) for side in ("a", "b")}
    day = {side: totals([*base, *items], CORE) for side, items in meals.items()}
    share = {side: _shares(t) for side, t in day.items()}
    compared = [
        {**ref, "label": BY_KEY[ref["nutrient"]].label}
        | {side: _side(day[side], share[side], ref) for side in ("a", "b")}
        for ref in inputs["references"]
    ]
    return {
        "status": "done",
        "compared": compared,
        "totals": [
            {
                "key": k, "label": BY_KEY[k].label, "unit": BY_KEY[k].unit,
                "a": day["a"][k].as_dict(), "b": day["b"][k].as_dict(),
                "meal_a": totals(meals["a"], (k,))[k].as_dict(), "meal_b": totals(meals["b"], (k,))[k].as_dict(),
            }
            for k in CORE
        ],
        "other_meals": inputs["other_meals"],
    }  # fmt: skip
