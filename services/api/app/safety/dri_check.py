"""Compare the reference values the app uses with the National Academies' own tables (INC-08, P8A).

    uv run python -m app.safety.dri_check           # list differences; exit 1 when there are any
    uv run python -m app.safety.dri_check report    # rewrite docs/evaluation/dri_check.md

The app's values were read from Health Canada, which republishes the Dietary Reference Intakes. The two
`*national_academies.csv` files hold the same values read separately from the reports of the National Academies, by
their life-stage groups. Every value is compared in both directions, so a group that one side lacks is a difference too.
"""

import csv
import sys
from pathlib import Path

from app.core.config import REPO_ROOT, get_settings
from app.safety.dri import Dri, get_dri

REFERENCE = "dri_national_academies.csv"
EQUATIONS = "dri_eer_national_academies.csv"
REPORT = REPO_ROOT / "docs" / "evaluation" / "dri_check.md"
FIRST_AGE = 14  # the youngest age either file covers for most values


def _rows(name: str) -> list[dict[str, str]]:
    with (get_settings().science_data_dir / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _limit(raw: str) -> float | None:
    return float(raw) if raw else None


def compare(dri: Dri) -> tuple[list[tuple[str, str, str, str, str, str]], list[str]]:
    """(one line per National Academies value, the differences)"""
    lines, wrong = [], []
    reference = _rows(REFERENCE)
    for r in reference:
        ages = range(int(r["age_min"]), int(r["age_max"] or 100) + 1)
        want = (_limit(r["lower"]), _limit(r["upper"]), r["unit"])
        who = f"{r['sex']}, {r['age_min']}" + (f" to {r['age_max']}" if r["age_max"] else " and older")
        sex = None if r["sex"] == "any" else r["sex"]
        got = set()
        for age in ages:
            if r["kind"] == "AMDR" or age >= FIRST_AGE:
                found = dri.find(r["nutrient"], r["kind"], age, sex)
                got.add((found.lower, found.upper, found.unit) if found else None)
        same = got == {want}
        lines.append((r["nutrient"], r["kind"], who, _show(want), "same" if same else "DIFFERENT", r["url"]))
        if not same:
            wrong.append(f"{r['nutrient']} {r['kind']} ({who}): expected {want}, the app has {got}")
    covered = {(r["nutrient"], r["kind"], r["sex"]) for r in reference}
    wrong += [
        f"{v.nutrient} {v.kind} ({v.sex}): not compared, no National Academies row"
        for v in dri.values if (v.nutrient, v.kind, v.sex) not in covered
    ]  # fmt: skip
    ours = {(e.sex, e.activity): (e.intercept, e.age, e.height_cm, e.weight_kg) for e in dri.equations}
    theirs = {
        (r["sex"], r["activity"]): tuple(
            float(r[k]) for k in ("intercept", "age_coef", "height_cm_coef", "weight_kg_coef")
        )
        for r in _rows(EQUATIONS)
    }
    for k in sorted(ours.keys() | theirs.keys()):
        if ours.get(k) != theirs.get(k):
            wrong.append(f"energy equation {k}: expected {theirs.get(k)}, the app has {ours.get(k)}")
    return lines, wrong


def _show(want: tuple[float | None, float | None, str]) -> str:
    low, high, unit = want
    if low is not None and high is not None:
        return f"{low:g} to {high:g} {unit}"
    return f"{low:g} {unit}" if low is not None else f"up to {high:g} {unit}"


def report() -> str:
    lines, wrong = compare(get_dri())
    equations = _rows(EQUATIONS)
    names = {"age_coef": "age (years)", "height_cm_coef": "height (cm)", "weight_kg_coef": "weight (kg)"}
    out = [
        "# Reference values: check against the National Academies",
        "",
        "Written by `python -m app.safety.dri_check report`. The app's values were read from Health Canada; the values "
        "below were read separately from the reports of the National Academies (USA), which set them.",
        "",
        f"**Result: {len(lines)} reference values and {len(equations)} energy equations compared, "
        f"{len(wrong)} differences.**",
        "",
        *[f"- {w}" for w in wrong],
        *([""] if wrong else []),
        "The pages were read by Claude Code, not by a dietitian. A person should open the sources and confirm the "
        "values before the project claims a clinical check.",
        "",
        "| Nutrient | Kind | Who | National Academies | The app |",
        "|---|---|---|---|---|",
        *[f"| {n} | {k} | {who} | {value} | {same} |" for n, k, who, value, same, _ in lines],
        "",
        "## Estimated energy requirement, adults 19 and older (kcal/day)",
        "",
        "For adults with a stable weight the report sets this equal to total energy expenditure.",
        "",
        "| Sex | Activity | Start | " + " | ".join(names.values()) + " |",
        "|---|---|---|---|---|---|",
        *[
            f"| {r['sex']} | {r['activity'].replace('_', ' ')} | {r['intercept']} | "
            + " | ".join(r[k] for k in names) + " |"
            for r in equations
        ],
        "",
        "## Sources",
        "",
        *[f"- {t}: {u}" for t, u in dict.fromkeys((r["table"], r["url"]) for r in [*_rows(REFERENCE), *equations])],
        "",
    ]  # fmt: skip
    return "\n".join(out)


def main(args: list[str]) -> int:
    if args == ["report"]:
        Path(REPORT).write_text(report(), encoding="utf-8")
        print(f"Wrote {REPORT}")
        return 0
    lines, wrong = compare(get_dri())
    print("\n".join(wrong) or f"All {len(lines)} values and the energy equations agree.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
