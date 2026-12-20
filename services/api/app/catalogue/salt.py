"""The salt in the catalogue's recipes, and where each amount comes from (INC-08, P8A).

    uv run python -m app.catalogue.salt            # compare meals.yaml with the plan; exit 1 when they differ
    uv run python -m app.catalogue.salt report     # rewrite docs/evaluation/recipe_salt.md

FDC records for cooked foods are mostly "without salt", so recipes need salt of their own. `salt_plan.csv` says which
foods of a meal are salted and on what basis; `salt_basis.csv` gives the sodium level (mg per 100 g) and its source:
  measured  the cooked dish, or the nearest one, analysed in a laboratory: its foods are brought to that level
  usda      the same food in the USDA tables, cooked with salt or canned with salt: brought to that level
  rate      USDA's own assumption for salted cooking, added to foods without such a record
Salt = the missing sodium / the sodium in table salt, rounded to 0.1 g. A reviewer who changes an amount in meals.yaml
changes the plan or the basis too. The amount of an approved recipe (app.catalogue.review) is never compared.
"""

import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from app.catalogue.files import CATALOGUE_DIR, CatalogueEntry, read_meals
from app.core.config import REPO_ROOT
from app.nutrition.fdc_load import SUBSET_DIR

SALT_FDC = 173468  # "Salt, table"
SODIUM_ID = "1093"
USDA_RATE = 236.0  # mg of sodium per 100 g: lentils with salt 238 - without salt 2 (SR28), the same for most records
REPORT = REPO_ROOT / "docs" / "evaluation" / "recipe_salt.md"


@dataclass(frozen=True)
class Basis:
    key: str
    kind: str
    sodium: float | None
    low: float | None
    high: float | None
    description: str
    source: str


@dataclass(frozen=True)
class Part:
    basis: Basis
    foods: list[str]
    grams: float
    sodium_before: float
    sodium_added: float


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _num(value: str) -> float | None:
    return float(value) if value else None


def read_basis() -> dict[str, Basis]:
    return {
        r["basis"]: Basis(
            r["basis"], r["kind"], _num(r["sodium_mg_per_100g"]), _num(r["low"]), _num(r["high"]),
            r["description"], r["source"],
        )
        for r in _rows(CATALOGUE_DIR / "salt_basis.csv")
    }  # fmt: skip


def sodium_per_100g() -> dict[int, float]:
    return {
        int(r["fdc_id"]): float(r["amount"])
        for folder in sorted(SUBSET_DIR.iterdir())
        for r in _rows(folder / "food_nutrient.csv")
        if r["nutrient_id"] == SODIUM_ID
    }


def plan(entries: list[CatalogueEntry]) -> dict[str, list[Part]]:
    """meal id -> its salted parts. Raises when the plan names a meal or a food that is not in the catalogue."""
    sodium, basis = sodium_per_100g(), read_basis()
    meals = {e.id: e for e in entries}
    out: dict[str, list[Part]] = {}
    for r in _rows(CATALOGUE_DIR / "salt_plan.csv"):
        foods = {i.name: i for i in meals[r["meal_id"]].ingredients if i.fdc_id != SALT_FDC}
        names = list(foods) if r["foods"] == "*" else r["foods"].split("|")
        grams = sum(foods[n].grams for n in names)
        before = sum(foods[n].grams * sodium[foods[n].fdc_id] / 100 for n in names)
        b = basis[r["basis"]]
        added = USDA_RATE * grams / 100 if b.sodium is None else max(0.0, b.sodium * grams / 100 - before)
        out.setdefault(r["meal_id"], []).append(Part(b, names, grams, before, added))
    return out


def salt_grams(parts: list[Part]) -> float:
    return round(sum(p.sodium_added for p in parts) / (sodium_per_100g()[SALT_FDC] / 100), 1)


def in_recipe(entry: CatalogueEntry) -> float:
    return sum(i.grams for i in entry.ingredients if i.fdc_id == SALT_FDC)


def problems() -> list[str]:
    entries, _ = read_meals()
    planned = plan(entries)
    out = []
    for e in entries:
        want, have = salt_grams(planned.get(e.id, [])), in_recipe(e)
        if not e.reviewed and abs(want - have) > 1e-9:
            out.append(f"{e.id}: meals.yaml has {have} g of salt, the plan gives {want} g")
    return out


def report() -> str:
    entries, _ = read_meals()
    planned, sodium = plan(entries), sodium_per_100g()
    lines = [
        "# Salt in the catalogue's recipes",
        "",
        "Written by `python -m app.catalogue.salt report` from `data/catalogue/salt_plan.csv`, `salt_basis.csv` and "
        "`meals.yaml`. The method is in `services/api/app/catalogue/salt.py`.",
        "",
        "**These are estimates and no person has reviewed them.** The measured dishes are Lebanese, one sample per "
        "region, and differ up to about four times between regions. No laboratory values for Egyptian dishes were "
        "found. "
        'Most USDA "with salt" values are calculated with a fixed rate, not measured.',
        "",
        "## Amount per meal",
        "",
        "Sodium is for the whole meal. The daily level in the safety check is 2,300 mg.",
        "",
        "| Meal | Salt added | Sodium before | Sodium now | Basis |",
        "|---|---|---|---|---|",
    ]
    for e in entries:
        before = sum(i.grams * sodium[i.fdc_id] / 100 for i in e.ingredients if i.fdc_id != SALT_FDC)
        now = before + in_recipe(e) * sodium[SALT_FDC] / 100
        why = ", ".join(dict.fromkeys(p.basis.key for p in planned.get(e.id, []))) or "no salt added"
        lines.append(f"| {e.name} | {in_recipe(e):.1f} g | {before:,.0f} mg | {now:,.0f} mg | {why} |")
    lines += [
        "",
        "## Where the levels come from",
        "",
        "| Basis | Sodium per 100 g | Range | Source |",
        "|---|---|---|---|",
    ]
    for b in read_basis().values():
        level = f"{b.sodium:g} mg" if b.sodium is not None else f"+{USDA_RATE:g} mg"
        span = f"{b.low:g} to {b.high:g}" if b.low is not None and b.high is not None else "not given"
        lines.append(f"| {b.key} | {level} | {span} | {b.description}. {b.source} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        REPORT.write_text(report(), encoding="utf-8", newline="\n")
        print(f"wrote {REPORT.name}")
    found = problems()
    print("\n".join(found) or "Every unreviewed recipe has the salt its plan gives.")
    sys.exit(1 if found else 0)
