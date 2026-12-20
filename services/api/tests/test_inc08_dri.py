"""INC-08 (P8A): the reference values agree with the National Academies' own tables."""

from dataclasses import replace

from app.safety import dri_check
from app.safety.dri import Dri, get_dri


def test_every_value_and_equation_agrees() -> None:
    lines, wrong = dri_check.compare(get_dri())
    assert wrong == []
    assert len(lines) == 55


def test_a_wrong_value_is_found() -> None:
    dri = get_dri()
    values = tuple(
        replace(v, upper=2500.0) if (v.nutrient, v.kind, v.sex, v.age_min) == ("sodium", "CDRR", "male", 19) else v
        for v in dri.values
    )
    equations = (replace(dri.equations[0], weight_kg=14.2), *dri.equations[1:])
    wrong = dri_check.compare(Dri(values, equations))[1]
    assert len(wrong) == 2 and "sodium CDRR" in wrong[0] and "energy equation" in wrong[1]
    assert len(dri_check.compare(Dri(dri.values[1:], dri.equations))[1]) == 1  # a missing row is a difference


def test_the_report_is_up_to_date() -> None:
    assert dri_check.REPORT.read_text(encoding="utf-8") == dri_check.report()
