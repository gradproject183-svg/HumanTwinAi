"""Who the weight model may be run for (CLAUDE.md rule 7). A refusal says why and, if possible, what to fill in.

Reasons stop the run. Cautions let it run but say the model may not apply.
"""

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from app.safety.checks import active_medicines
from app.safety.dri import age_on

MIN_AGE = 18
MAX_TESTED_AGE = 78  # the resting-energy equation (Mifflin-St Jeor 1990) was made with people of 19 to 78
BMI_LOW, BMI_HIGH = 18.5, 40.0  # WHO: underweight, obesity class III
# A weight forecast can do harm here, so none is made. Names are matched as words, in English and Arabic
_EATING_DISORDER = re.compile(
    r"anorexi|bulimi|binge.?eating|eating disorder|فقدان الشهية|الشره|اضطراب.{0,6}الأكل", re.I
)


def _reason(code: str, text: str, fix: str | None = None) -> dict[str, Any]:
    return {"code": code, "text": text, "fix": fix}


def weight_model(snapshot: Mapping[str, Any], day: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(reasons not to run, cautions)."""
    person = snapshot.get("person", {})
    age, sex, pregnancy = age_on(person.get("date_of_birth"), day), person.get("sex"), person.get("pregnancy")
    height, weight = person.get("height_cm"), person.get("weight_kg")
    conditions = [str(c) for c in snapshot.get("conditions", {}).get("items", [])]
    no: list[dict[str, Any]] = []

    if age is None:
        no.append(_reason("age_missing", "Your date of birth is missing, and the model depends on age.", "about"))
    elif age < MIN_AGE:
        no.append(
            _reason("under_18", "This weight model was made for adults. It is not run for anyone under 18, because "
                    "growing bodies use energy differently.")
        )  # fmt: skip
    if pregnancy in ("pregnant", "breastfeeding"):
        no.append(
            _reason(pregnancy, f"You recorded that you are {pregnancy}. The model does not cover the energy that "
                    f"{'pregnancy' if pregnancy == 'pregnant' else 'breastfeeding'} needs, so it is not run.")
        )  # fmt: skip
    if sex is None:
        no.append(_reason("sex_missing", "Your sex is missing, and the model's equations depend on it.", "about"))
    elif sex not in ("female", "male"):
        no.append(
            _reason("sex_not_covered", "The published model only has equations for female and male bodies, so it "
                    "cannot be run for the sex you recorded.")
        )  # fmt: skip
    elif sex == "female" and pregnancy not in ("no", "pregnant", "breastfeeding") and (age is None or age >= MIN_AGE):
        no.append(
            _reason("pregnancy_unknown", "Tell us whether you are pregnant or breastfeeding. The model does not "
                    "apply then, and a blank answer is not taken as no.", "about")
        )  # fmt: skip
    if height is None:
        no.append(_reason("height_missing", "Your height is missing, and the model needs it.", "about"))
    if weight is None:
        no.append(_reason("weight_missing", "Your weight is missing, and the model starts from it.", "about"))
    if any(_EATING_DISORDER.search(c) for c in conditions):
        no.append(
            _reason("eating_disorder", "You recorded an eating disorder. Weight forecasts are not shown, because they "
                    "can do harm. A doctor or dietitian can help you with your goals.")
        )  # fmt: skip
    if no:
        return no, []

    notes: list[dict[str, Any]] = []
    bmi = float(weight) / (float(height) / 100) ** 2
    if bmi < BMI_LOW or bmi >= BMI_HIGH:
        where = "below 18.5" if bmi < BMI_LOW else "40 or above"
        notes.append(_reason("bmi", f"Your body mass index is {where}. The model may not apply well there."))
    if age is not None and age > MAX_TESTED_AGE:
        notes.append(_reason("age", f"The resting-energy equation was made with people up to {MAX_TESTED_AGE}."))
    if conditions:
        notes.append(
            _reason("conditions", f"You recorded {', '.join(conditions)}. The model was not tested for it, and some "
                    "conditions change how the body regulates weight, so it may not apply.")
        )  # fmt: skip
    elif snapshot.get("conditions", {}).get("declared", "unknown") == "unknown":
        notes.append(_reason("conditions_unknown", "Your health conditions are not filled in, so none were considered.",
                             "conditions"))  # fmt: skip
    if active_medicines(snapshot, day):
        notes.append(_reason("medicines", "Some medicines change body weight. The model does not know about yours."))
    return [], notes
