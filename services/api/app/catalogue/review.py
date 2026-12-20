"""A dietitian's review of the catalogue's recipes, as one Excel sheet that goes out and comes back (INC-08, P8A).

    python -m app.catalogue.review sheet recipes.xlsx    # write the sheet: one row per recipe that needs a review
    python -m app.catalogue.review check recipes.xlsx    # read the filled sheet and show what it would record
    python -m app.catalogue.review record recipes.xlsx   # the same, and write it to data/catalogue/reviews.csv
    python -m app.catalogue.review status                # how many recipes are approved, waiting or out of date

There is no reviewer screen in the app (Chapter 3 has no such role), so the decision is taken in the sheet and recorded
here. An approval belongs to the recipe exactly as it was shown: every row carries a code made from the ingredients,
grams and records. When the recipe changes afterwards, the code no longer fits, and the recipe counts as not reviewed
again. "change" and "reject" never change a recipe by themselves: they are listed, and the team edits meals.yaml.
Load the catalogue afterwards (python -m app.catalogue.loader), which carries the approvals into the app.
"""

import csv
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.catalogue.files import (
    DECISIONS,
    REVIEW_FIELDS,
    REVIEWS_FILE,
    CatalogueEntry,
    Review,
    fingerprint,
    read_meals,
    read_reviews,
)
from app.catalogue.salt import SALT_FDC, Part, plan
from app.nutrition.fdc_load import SUBSET_DIR

NUTRIENTS = {"1008": "Energy (kcal)", "1003": "Protein (g)", "1005": "Carbohydrate (g)", "1004": "Fat (g)",
             "1093": "Sodium (mg)"}  # fmt: skip
COLUMNS = {
    "Recipe id": 26, "Meal": 34, "Cuisine": 16, "Eaten at": 14, "Ingredients (g, as eaten)": 58, "Added salt (g)": 10,
    **{n: 11 for n in NUTRIENTS.values()}, "Allergens the app finds": 20, "Assumptions": 46, "Code": 14,
    "Decision": 12, "Comment": 40, "Reviewer": 22, "Role": 20, "Date": 13,
}  # fmt: skip
ANSWERS = ("Decision", "Comment", "Reviewer", "Role", "Date")
HELP = [
    "Please check for each recipe: are the ingredients and portions a normal serving, is the salt reasonable, and are "
    "the allergens complete?",
    "Decision: approve (right as shown), change (say what in the comment) or reject (should not be suggested).",
    "Reviewer, role and date are needed for every decision. Leave the decision empty to skip a recipe.",
    "Please do not edit the other columns: an approval counts only for the recipe exactly as shown.",
    "Nutrients are calculated from USDA FoodData Central for the grams shown. Salt is an estimate; the basis is in "
    "docs/evaluation/recipe_salt.md. Names are stored in the project's public repository.",
]


def _per_100g() -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = {}
    for folder in sorted(SUBSET_DIR.iterdir()):
        with (folder / "food_nutrient.csv").open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["nutrient_id"] in NUTRIENTS and r["amount"]:
                    out[r["fdc_id"], r["nutrient_id"]] = float(r["amount"])
    return out


def _row(e: CatalogueEntry, per: dict[tuple[str, str], float], salt: list[Part]) -> dict[str, str | float | None]:
    def total(nutrient: str) -> float | None:
        values = [per.get((str(i.fdc_id), nutrient)) for i in e.ingredients]
        if any(v is None for v in values):
            return None  # a missing value stays empty, it is not zero
        return round(sum(v * i.grams / 100 for v, i in zip(values, e.ingredients, strict=True) if v is not None), 1)

    foods = [i for i in e.ingredients if i.fdc_id != SALT_FDC]
    notes = [i.note for i in foods if i.note]
    notes += [f"Salt is an estimate from: {p.basis.description}" for p in salt]
    return {
        "Recipe id": e.id, "Meal": e.name, "Cuisine": e.cuisine, "Eaten at": ", ".join(e.meal_types),
        "Ingredients (g, as eaten)": "\n".join(f"{i.grams:g} g  {i.name}" for i in foods),
        "Added salt (g)": round(sum(i.grams for i in e.ingredients if i.fdc_id == SALT_FDC), 1),
        **{label: total(n) for n, label in NUTRIENTS.items()},
        "Allergens the app finds": ", ".join(sorted(_allergens(e))) or "none found",
        "Assumptions": "\n".join(dict.fromkeys(notes)), "Code": fingerprint(e),
    }  # fmt: skip


def _allergens(e: CatalogueEntry) -> set[str]:
    """What the app's allergy check finds in the recipe, so the reviewer sees what is missing."""
    from app.analyzer.mapping import allergy_flags
    from app.kg.bridge import get_allergens, get_kg

    kg = get_kg()
    if not kg.ok:
        raise RuntimeError("The knowledge graph is not available, so the allergens cannot be listed.")
    asked = [{"predicted_name": i.kg, "contains_kg": i.contains, "contains": i.contains} for i in e.ingredients]
    found = allergy_flags(kg, asked, sorted(get_allergens().groups))
    return {f["allergen"].lower() for flags in found.values() for f in flags}


def write_sheet(path: Path) -> int:
    entries = [e for e in read_meals()[0] if not e.reviewed and not e.fixture]
    per, salt = _per_100g(), plan(read_meals()[0])
    book = Workbook()
    about = book.active
    assert about is not None
    about.title = "How to review"
    about.column_dimensions["A"].width = 110
    for n, text in enumerate(["HumanTwin AI: recipe review", *HELP], start=1):
        cell = about.cell(n, 1, text)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.font = Font(bold=n == 1, size=14 if n == 1 else 11)
    sheet = book.create_sheet("Recipes")
    for c, (title, width) in enumerate(COLUMNS.items(), start=1):
        cell = sheet.cell(1, c, title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F6F54" if title in ANSWERS else "3B4A54")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[cell.column_letter].width = width
    for r, entry in enumerate(entries, start=2):
        values = _row(entry, per, salt.get(entry.id, []))
        for c, title in enumerate(COLUMNS, start=1):
            cell = sheet.cell(r, c, values.get(title))
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if title in ANSWERS:
                cell.fill = PatternFill("solid", fgColor="EAF4F0")
            if title == "Date":
                cell.number_format = "yyyy-mm-dd"
    titles = list(COLUMNS)
    letter = sheet.cell(1, titles.index("Decision") + 1).column_letter
    choice = DataValidation(type="list", formula1=f'"{",".join(DECISIONS)}"', allow_blank=True, showErrorMessage=True)
    sheet.add_data_validation(choice)
    choice.add(f"{letter}2:{letter}{len(entries) + 1}")
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.page_setup.orientation = "landscape"
    book.save(path)
    return len(entries)


@dataclass
class Result:
    reviews: list[Review]
    problems: list[str]
    skipped: int


def _day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None


def read_sheet(path: Path, today: date | None = None) -> Result:
    """The decisions in a filled sheet. A row that is incomplete or about another version of a recipe is a problem and
    is never recorded."""
    entries = {e.id: e for e in read_meals()[0]}
    rows = load_workbook(path, read_only=True, data_only=True)["Recipes"].iter_rows(values_only=True)
    titles = [str(t or "") for t in next(rows)]
    if missing := {"Recipe id", "Code", *ANSWERS} - set(titles):
        raise ValueError(f"The sheet has no column {', '.join(sorted(missing))}.")
    out, seen = Result([], [], 0), set[str]()
    for n, cells in enumerate(rows, start=2):
        row = dict(zip(titles, cells, strict=False))
        text = {k: str(row.get(k) or "").strip() for k in titles}
        meal, decision = text["Recipe id"], text["Decision"].lower()
        if not meal and not decision:
            continue
        if not decision:
            out.skipped += 1
            continue
        wrong = []
        day, entry = _day(row.get("Date")), entries.get(meal)
        if decision not in DECISIONS:
            wrong.append(f"the decision '{decision}' is not one of {', '.join(DECISIONS)}")
        if entry is None:
            wrong.append("this recipe is no longer in the catalogue")
        elif text["Code"] != fingerprint(entry):
            wrong.append("the recipe has changed since the sheet was made; it needs a new review")
        if meal in seen:
            wrong.append("there are two rows for this recipe")
        if not text["Reviewer"] or not text["Role"]:
            wrong.append("the reviewer's name and role are needed")
        if day is None:
            wrong.append("the date must be a date, for example 2026-12-20")
        elif day > (today or date.today()):
            wrong.append("the date is in the future")
        if decision in ("change", "reject") and not text["Comment"]:
            wrong.append("say in the comment what is wrong")
        seen.add(meal)
        if wrong or day is None:
            out.problems.append(f"row {n}, {meal or 'no recipe id'}: {'; '.join(wrong)}")
            continue
        out.reviews.append(
            Review(meal_id=meal, code=text["Code"], decision=decision, reviewer=text["Reviewer"], role=text["Role"],
                   reviewed_on=day, comment=text["Comment"])
        )  # fmt: skip
    return out


def record(reviews: list[Review], path: Path = REVIEWS_FILE) -> int:
    """Append the decisions that are not recorded yet. Earlier decisions stay: the newest one counts."""
    known = read_reviews(path)
    new = [r for r in reviews if r not in known]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, REVIEW_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(r.model_dump(mode="json") for r in [*known, *new])
    return len(new)


def status() -> str:
    entries = [e for e in read_meals()[0] if not e.fixture]
    latest = {r.meal_id: r for r in read_reviews()}
    lines, approved, waiting = [], 0, 0
    for e in entries:
        r = latest.get(e.id)
        if e.reviewed:
            approved += 1
        elif r is None:
            waiting += 1
        elif r.code != fingerprint(e):
            lines.append(f"  - {e.id}: changed after the review of {r.reviewed_on}; needs a new one")
        else:
            lines.append(f"  - {e.id}: {r.decision} ({r.reviewer}, {r.reviewed_on}): {r.comment}")
    head = f"Recipes: {len(entries)}; approved: {approved}; not reviewed: {waiting}; to act on: {len(lines)}"
    return "\n".join([head, *lines])


def main(args: list[str]) -> int:
    if args == ["status"]:
        print(status())
        return 0
    if len(args) != 2 or args[0] not in ("sheet", "check", "record"):
        print(__doc__)
        return 2
    path = Path(args[1])
    if args[0] == "sheet":
        if path.exists():
            print(f"{path} exists already and may hold decisions. Choose another name.")
            return 1
        print(f"Wrote {write_sheet(path)} recipes to {path}.")
        return 0
    result = read_sheet(path)
    for p in result.problems:
        print(f"Not recorded: {p}")
    counts = ", ".join(f"{d}: {sum(r.decision == d for r in result.reviews)}" for d in DECISIONS)
    print(f"Decisions: {counts}; left empty: {result.skipped}; with a problem: {len(result.problems)}")
    if args[0] == "record":
        print(f"New in {REVIEWS_FILE.name}: {record(result.reviews)}")
    return 1 if result.problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
