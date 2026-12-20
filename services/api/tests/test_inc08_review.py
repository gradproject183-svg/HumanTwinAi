"""INC-08 (P8A): the recipe review sheet. Only a named person's approval of the exact recipe counts."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from app.catalogue import review
from app.catalogue.files import MEALS_FILE, Review, fingerprint, read_meals, read_reviews

TODAY = date(2026, 12, 20)
GOOD = {"Decision": "approve", "Reviewer": "Test Person", "Role": "Dietitian", "Date": date(2026, 12, 19)}


@pytest.fixture(scope="module")
def blank(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sheet") / "recipes.xlsx"
    assert review.write_sheet(path) == sum(not e.reviewed and not e.fixture for e in read_meals()[0])
    return path


def fill(blank: Path, out: Path, answers: dict[str, dict[str, Any]]) -> Path:
    book = load_workbook(blank)
    sheet = book["Recipes"]
    col = {str(c.value): c.column for c in sheet[1]}
    for row in range(2, sheet.max_row + 1):
        for title, value in answers.get(str(sheet.cell(row, 1).value), {}).items():
            sheet.cell(row, col[title]).value = value
    book.save(out)
    return out


def test_the_sheet_shows_what_a_reviewer_needs(blank: Path) -> None:
    rows = list(load_workbook(blank)["Recipes"].iter_rows(values_only=True))
    row = next(dict(zip(rows[0], r, strict=True)) for r in rows if r[0] == "greek-yogurt-strawberries-walnuts")
    assert "200 g  " in str(row["Ingredients (g, as eaten)"])
    found = str(row["Allergens the app finds"])
    assert "milk" in found and "nut" in found
    # 200 g yogurt at 97 + 100 g strawberries at 32 + 20 g walnuts at 654 + 10 g honey at 304 = 387.2
    assert row["Energy (kcal)"] == pytest.approx(387.2, abs=0.5)
    assert row["Decision"] is None  # nothing is decided in advance


def test_decisions_are_read_and_bad_rows_are_refused(blank: Path, tmp_path: Path) -> None:
    filled = fill(blank, tmp_path / "filled.xlsx", {
        "dal-rice": GOOD,
        "chana-masala-roti": GOOD | {"Decision": "change", "Comment": "More chickpeas, 200 g"},
        "rajma-rice": GOOD | {"Decision": "reject"},  # no comment
        "minestrone": GOOD | {"Reviewer": None},
        "eg-koshari": GOOD | {"Date": "20/12/2026"},  # day or month first is not clear
        "shepherds-pie": GOOD | {"Date": date(2026, 12, 21)},
        "mango-lassi": GOOD | {"Code": "000000000000"},  # another version of the recipe
        "borscht-rye": GOOD | {"Decision": "ok"},
    })  # fmt: skip
    got = review.read_sheet(filled, TODAY)
    assert {(r.meal_id, r.decision) for r in got.reviews} == {("dal-rice", "approve"), ("chana-masala-roti", "change")}
    text = "\n".join(got.problems)
    for meal, reason in {"rajma-rice": "say in the comment", "minestrone": "name and role", "eg-koshari": "a date",
                         "shepherds-pie": "in the future", "mango-lassi": "has changed",
                         "borscht-rye": "is not one of"}.items():  # fmt: skip
        assert any(meal in p and reason in p for p in got.problems), text
    assert len(got.problems) == 6


def test_an_approval_ends_when_the_recipe_changes(tmp_path: Path) -> None:
    entry = next(e for e in read_meals()[0] if e.id == "dal-rice")
    file = tmp_path / "reviews.csv"
    ok = Review(meal_id="dal-rice", code=fingerprint(entry), decision="approve", reviewer="Test Person",
                role="Dietitian", reviewed_on=TODAY)  # fmt: skip
    assert review.record([ok], file) == 1
    assert review.record([ok], file) == 0  # reading the same sheet twice changes nothing
    assert read_reviews(file) == [ok]

    def reviewed(meals: Path) -> bool:
        return next(e.reviewed for e in read_meals(meals, file)[0] if e.id == "dal-rice")

    assert reviewed(MEALS_FILE)
    changed = tmp_path / "meals.yaml"
    text = MEALS_FILE.read_text(encoding="utf-8")
    start = text.index("  - id: dal-rice\n")
    changed.write_text(text[:start] + text[start:].replace("grams: 180", "grams: 190", 1), encoding="utf-8")
    assert not reviewed(changed)
    later = ok.model_copy(update={"decision": "reject", "comment": "Too little protein"})
    review.record([later], file)
    assert not reviewed(MEALS_FILE)  # the newest decision counts
