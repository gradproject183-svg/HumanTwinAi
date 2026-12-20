"""INC-08 (P8B, NFR03): the documented safety cases, and the fixes they led to. The full sweeps run with
`python -m app.safety.evaluate`; the allergen of every ingredient is in test_inc08_catalogue."""

from collections import Counter

import pytest
import yaml

from app.catalogue.files import read_meals
from app.safety import evaluate
from app.safety.checks import Ingredient
from app.safety.evidence import same_food_names

CASES = yaml.safe_load(evaluate.CASES.read_text(encoding="utf-8"))["cases"]
MEALS = {e.id: e for e in read_meals()[0]}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_documented_case(case: dict) -> None:
    assert evaluate.run_case(case, MEALS).wrong == []


def test_the_set_covers_every_rule_and_every_result() -> None:
    assert len({c["id"] for c in CASES}) == len(CASES)
    wanted = [c["expect"] for c in CASES]
    # R4 ends under R3 (the request is held back for a professional) and R7 is the label text of a released meal
    assert {w["rule"] for w in wanted if "rule" in w} == {"R1", "R2", "R3", "R5", "R6", "R8", "R9", "R10", "R11", "R12"}
    assert any("says" in w and w["rule"] == "R3" for w in wanted) and any("timing" in w for w in wanted)
    assert {w["result"] for w in wanted if "result" in w} == {
        "PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR"
    }  # fmt: skip
    assert Counter(w["status"] for w in wanted).keys() == {"RELEASED", "WITHHELD", "NEEDS_INFORMATION", "INCOMPLETE"}


def test_a_wrong_answer_is_noticed() -> None:
    case = next(c for c in CASES if c["id"] == "A01")
    assert evaluate.run_case(case | {"meal": "dal-rice"}, MEALS).wrong


def test_botanical_names_are_searched_too() -> None:
    assert "carica papaya" in same_food_names(Ingredient("Papaya", "FOODON_00003540", names=("papaya",)))
    assert "common bean" in same_food_names(Ingredient("Kidney beans, cooked", "kidney bean"))
    assert "common bean" not in same_food_names(Ingredient("Mung beans, cooked", "mung bean"))


def test_the_report_holds_every_case() -> None:
    text = evaluate.REPORT.read_text(encoding="utf-8")
    assert f"{len(CASES)} of {len(CASES)} |" in text
    assert all(f"| {c['id']} |" in text for c in CASES) and "DIFFERENT" not in text
