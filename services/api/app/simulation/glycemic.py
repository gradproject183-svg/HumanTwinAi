"""Level 3: glycemic load = glycemic index x available carbohydrate (g) / 100 per food, added up per meal.

A food without a tested index, or without a carbohydrate or fibre value, stays unknown; the meal's load is then
"at least" the known part. Index values come from data/science/gi_values.csv (Atkinson et al. 2021).
"""

import csv
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

LOW_MAX, HIGH_MIN = 10, 20  # low <= 10, intermediate 11-19, high >= 20 for one serving of a food


@lru_cache
def gi_values(folder: Path) -> dict[str, dict[str, Any]]:
    with (folder / "gi_values.csv").open(encoding="utf-8", newline="") as f:
        return {
            r["fdc_id"]: {
                "gi": int(r["gi"]), "low": int(r["gi_low"]), "high": int(r["gi_high"]), "rows": r["table_rows"],
                "item": r["table_item"], "match": r["match"], "basis": r["basis"], "note": r["note"],
            }
            for r in csv.DictReader(f)
        }  # fmt: skip


def band(load: float) -> str:
    value = round(load)
    return "low" if value <= LOW_MAX else "high" if value >= HIGH_MIN else "medium"


def meal_load(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Items: name, grams, carbohydrate_100g, fibre_100g (null = unknown), gi (a row of `gi_values`, or null)."""
    foods: list[dict[str, Any]] = []
    for it in items:
        carb, fibre, gi = it["carbohydrate_100g"], it["fibre_100g"], it["gi"]
        grams = float(it["grams"])
        available = None
        if carb is not None and (fibre is not None or float(carb) == 0):
            available = max(0.0, (float(carb) - float(fibre or 0)) * grams / 100)
        load = low = high = None
        why = None
        if available == 0:
            load = low = high = 0.0
        elif available is None:
            why = "Its carbohydrate or fibre value is unknown."
        elif gi is None:
            why = "It has no tested glycemic index in the tables."
        else:
            load, low, high = (gi[k] * available / 100 for k in ("gi", "low", "high"))
        foods.append(
            {
                "name": it["name"], "grams": grams,
                "available_carbs_g": None if available is None else round(available, 1),
                "gi": gi if available else None,
                "load": None if load is None else round(load, 1),
                "low": None if low is None else round(low, 1),
                "high": None if high is None else round(high, 1),
                "band": None if load is None else band(load), "why_unknown": why,
            }
        )  # fmt: skip
    # sum the shown one-decimal values, so the list on screen adds up to the total on screen
    known = [f for f in foods if f["load"] is not None]
    unknown = [f for f in foods if f["load"] is None]
    carbs = [f["available_carbs_g"] for f in unknown]
    if unknown and not any(f["load"] for f in known):
        known = []  # only oil or meat is known: "at least 0" would read as zero, so the meal's load is unknown
    total = round(sum(f["load"] for f in known), 1) if known else None
    return {
        "foods": foods,
        "load": total,
        "low": round(sum(f["low"] for f in known), 1) if known else None,
        "high": round(sum(f["high"] for f in known), 1) if known else None,
        "complete": not unknown,
        "band": band(total) if total is not None and not unknown else None,
        "unknown_foods": [f["name"] for f in unknown],
        "unknown_carbs_g": round(sum(carbs), 1) if all(c is not None for c in carbs) else None,
    }


def run(inputs: Mapping[str, Any]) -> dict[str, Any]:
    a, b = meal_load(inputs["a"]), meal_load(inputs["b"])
    return {"status": "done", "a": a, "b": b, "bigger": _bigger(a, b), "cut_offs": {"low": LOW_MAX, "high": HIGH_MIN}}


def _bigger(a: Mapping[str, Any], b: Mapping[str, Any]) -> str:
    """Which meal has the larger load, only when the ranges and the unknown foods leave no doubt."""

    def most(m: Mapping[str, Any]) -> float | None:
        """Largest load still possible if every unknown food acted like pure glucose (index 100)."""
        return None if m["unknown_carbs_g"] is None else (m["high"] or 0.0) + m["unknown_carbs_g"]

    for name, x, y in (("a", a, b), ("b", b, a)):
        top = most(y)
        if x["low"] is not None and top is not None and x["low"] > top:
            return name
    return "unclear"
