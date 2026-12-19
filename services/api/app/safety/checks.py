"""C6 Safety Engine: the mandatory checks and the verdict, as fixed rules (ported from the legacy safety.py).

No language model is called here, ever. Each check ends PASSED, FAILED, UNRESOLVED or NOT_APPLICABLE; ERROR is used
only when a tool (the knowledge graph) cannot answer. The graph supplies facts (rules R1-R12); this module turns the
facts into the release decision. Checks 1-3 decide exactly what the legacy code decided (tests/data/
legacy_safety_golden.json), with two additions: predicted ingredients (R9) and studies filed under a food's name (see
KnowledgeEvidence.name_studies). Check 4 now compares against the Dietary Reference Intakes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from app.nutrition.calculator import Total
from app.safety.dri import Dri, age_on

Result = Literal["PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR"]
Verdict = Literal["RELEASED", "WITHHELD", "NEEDS_INFORMATION", "INCOMPLETE"]
OK = ("PASSED", "NOT_APPLICABLE")
MAX_KG_MEDICINES = 10  # the graph's own limit per request
MAX_KG_ITEMS = 30
# FoodData Central values are for the food as recorded, mostly cooked without salt, and recipes do not list salt
SALT_NOTE = "Salt added while cooking or at the table is not counted; with it, the real sodium is higher."
PREGNANCY = ("pregnant", "breastfeeding")  # the reference values on file leave these out
WEIGHT_GOALS = ("weight_loss", "weight_maintenance")

# Where the user can add what is missing (the app turns it into a button)
Fix = Literal["about", "allergies", "medications", "preferences"]


@dataclass
class Check:
    check_type: str
    result: Result
    text: str
    rule: str | None = None
    ask: bool = False  # the user can settle it by adding information
    scope: Literal["meal", "person"] = "meal"  # "person": every other meal would end the same way
    fix: Fix | None = None
    limited: bool = False
    notes: list[str] = field(default_factory=list)  # what the result does not cover; always shown with it
    sources: list[dict[str, str]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Ingredient:
    """One food of the candidate. `kg` is the exact graph name or id; `contains` the source foods it is made of."""

    name: str
    kg: str | None
    contains: tuple[str, ...] = ()
    names: tuple[str, ...] = ()  # other names of the same food, for studies filed by name
    has_fdc: bool = True
    status: Literal["confirmed", "predicted", "unknown"] = "confirmed"


def active_medicines(snapshot: Mapping[str, Any], day: date) -> list[dict[str, Any]]:
    """Medicines not ended before this day. One without an end date counts as still taken."""
    return [m for m in snapshot.get("medications", []) if not m.get("end_date") or str(m["end_date"])[:10] >= str(day)]


def payload(
    items: Sequence[Ingredient], snapshot: Mapping[str, Any], meds: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], list[int]]:
    """The graph request, and for each graph item the index of the food it came from."""
    meal_items: list[dict[str, Any]] = []
    owner: list[int] = []
    for idx, it in enumerate(items):
        known = it.kg is not None and it.status != "unknown"
        for name in [it.kg, *it.contains] if known else [it.name]:
            meal_items.append(
                {
                    "name": name,
                    "status": it.status if known else "unknown",
                    "ingredients_complete": known and it.status == "confirmed",
                }
            )
            owner.append(idx)
    allergies = snapshot.get("allergies", {})
    declared = allergies.get("declared", "unknown")
    person = {
        "allergies": None if declared == "unknown" else [a["allergen"] for a in allergies.get("items", [])],
        "medications": [
            {"name": m["name"], "route": m.get("route") or "unknown"}
            | ({"set_id": m["product_set_id"]} if m.get("product_set_id") else {})
            for m in meds
        ],
    }
    return {"person": person, "meal": {"items": meal_items, "cross_contact": "unknown"}}, owner


def _owner_name(path: str, items: Sequence[Ingredient], owner: Sequence[int]) -> str:
    try:
        return items[owner[int(path.split("[")[1].split("]")[0])]].name
    except (IndexError, ValueError):
        return "An item"


# ---- 1 Foods known --------------------------------------------------------------------------------------------------


def foods_known(items: Sequence[Ingredient], kg: Mapping[str, Any] | None, error: str | None) -> Check:
    unknown = [i.name for i in items if i.kg is None or not i.has_fdc or i.status == "unknown"]
    if unknown:
        return Check(
            "foods_known",
            "UNRESOLVED",
            f'"{", ".join(unknown)}" is not a catalogue food, so its ingredients are unknown.',
        )
    if kg is None:
        return Check("foods_known", "ERROR", error or "The knowledge graph did not answer.")
    flat = kg["items"]
    unmapped = [x["name"] for x in flat if x["status"] != "unknown" and x["resolution"]["status"] != "RESOLVED"]
    if unmapped:
        return Check(
            "foods_known",
            "UNRESOLVED",
            f'Ingredient "{", ".join(unmapped)}" did not match exactly one food in the graph.',
        )
    return Check(
        "foods_known",
        "PASSED",
        "Every ingredient has a FoodData Central record and matches exactly one food in the knowledge graph.",
        evidence=[
            {"input": x["name"], "kg_id": x["resolution"]["entity"]["id"], "kg_name": x["resolution"]["entity"]["name"]}
            for x in flat
        ],
    )


# ---- 2 Allergies (R1, R2, R9, R10) ---------------------------------------------------------------------------------


def allergies(
    items: Sequence[Ingredient],
    owner: Sequence[int],
    snapshot: Mapping[str, Any],
    kg: Mapping[str, Any] | None,
    error: str | None,
) -> Check:
    kind = "allergies"
    if kg is None:
        return Check(kind, "ERROR", error or "The knowledge graph did not answer.")
    profile = snapshot.get("allergies", {})
    listed = [a["allergen"] for a in profile.get("items", [])]
    al = kg["allergy"]
    if al["confirmed_matches"]:
        hits = [
            {
                "food": _owner_name(m["path"], items, owner),
                "ingredient": m["ingredient"],
                "allergen": m["name"],
                "allergen_id": m["id"],
                "source_url": m["source_url"],
                "review_status": m["review_status"],
            }
            for m in al["confirmed_matches"]
        ]
        seen = dict.fromkeys((h["food"], h["allergen"]) for h in hits)
        return Check(
            kind, "FAILED", " ".join(f"{f} is linked to your recorded {a} allergy." for f, a in seen), rule="R1",
            evidence=hits,
            sources=[
                {"name": f"Allergen mapping: {h['allergen']}", "url": h["source_url"]} for h in hits if h["source_url"]
            ],
        )  # fmt: skip
    if profile.get("declared", "unknown") == "unknown":
        return Check(
            kind, "UNRESOLVED", 'Your allergies have not been filled in. Blank means unknown, not "none".',
            ask=True, scope="person", fix="allergies",
        )  # fmt: skip
    if al["unsupported_profile_allergies"]:
        names = ", ".join(al["unsupported_profile_allergies"])
        return Check(
            kind, "UNRESOLVED", f'"{names}" is outside the 9 allergen groups the knowledge graph covers, so '
            'no meal can be '
            "checked for it.", rule="R10", scope="person",
        )  # fmt: skip
    if al["potential_matches"]:
        names = ", ".join(dict.fromkeys(m["ingredient"] for m in al["potential_matches"]))
        return Check(
            kind, "UNRESOLVED", f'"{names}" is only a prediction and may match a recorded allergy. Confirm '
            'or correct it.',
            rule="R9", ask=True,
        )  # fmt: skip
    if al["uncertain_components"] and listed:
        names = ", ".join(dict.fromkeys(x["name"] for x in al["uncertain_components"]))
        return Check(kind, "UNRESOLVED", f'"{names}" may hide an allergen, so it cannot be cleared.', rule="R2")
    if not listed:
        return Check(kind, "NOT_APPLICABLE", "You stated that you have no allergies.")
    return Check(
        kind, "PASSED", f"No ingredient is linked in the knowledge graph to {', '.join(listed)}. This rests on the "
        "catalogue's ingredient list; cross-contact in the kitchen is not known.",
    )  # fmt: skip


# ---- 3 Medicines (R3-R8, R11, R12) ---------------------------------------------------------------------------------


def medicines(
    meds: Sequence[Mapping[str, Any]],
    kg: Mapping[str, Any] | None,
    error: str | None,
    name_studies: Sequence[Mapping[str, Any]] = (),
) -> Check:
    kind = "medicines"
    if not meds:
        return Check(kind, "NOT_APPLICABLE", "No medicine or supplement is recorded.")
    if len(meds) > MAX_KG_MEDICINES:
        return Check(
            kind, "UNRESOLVED", f"More than {MAX_KG_MEDICINES} medicines are recorded, which is more than "
            "can be checked.",
            scope="person",
        )  # fmt: skip
    if kg is None:
        return Check(kind, "ERROR", error or "The knowledge graph did not answer.")

    def ask(rule: str, text: str) -> Check:
        return Check(kind, "UNRESOLVED", text, rule=rule, ask=True, scope="person", fix="medications")

    for t in kg["meal_timing"]:
        status, name = t["status"], t["medication"]
        if status == "UNKNOWN_MEDICATION":
            return ask("R8", f'"{name}" did not match a medicine. No guess is made; enter its active ingredient.')
        if status == "PRODUCT_CONFIRMATION_REQUIRED":
            return ask("R6", f'Choose the exact product for "{name}". Label instructions differ between products.')
        if status == "PRODUCT_ID_NOT_MAPPED_TO_THIS_MEDICATION":
            return ask("R11", f'The chosen product label does not belong to "{name}".')
        if status == "NO_PRODUCT_LABEL_COVERAGE":
            return Check(
                kind, "UNRESOLVED", f'"{name}" has no product label in the knowledge graph (it covers 8 medicines), so '
                "meals cannot be checked against it.", scope="person",
            )  # fmt: skip
    for c in [*kg["food_drug"]["checks"], *name_studies]:
        if c["status"] in ("HUMAN_STUDY_EVIDENCE_FOUND", "QUALITY_REVIEW_REQUIRED"):
            records = [*c["records"], *c.get("quarantined_records", [])]
            count = c["matched_records"] or len(records)
            effects = sorted({r["source_effect"] for r in records})
            note = " The studies report different effects, and none is picked here." if len(effects) > 1 else ""
            food = c.get("label") or (c["food"].get("entity") or {}).get("name") or c["food"]["input"]
            return Check(
                kind, "UNRESOLVED", f"{food} + {c['drug']['input']}: {count} human study record(s) exist for this "
                f"pair. A pharmacist or doctor needs to review it.{note}",
                rule="R3",
                evidence=[{"pmid": r["pmid"], "title": r["title"], "effect": r["source_effect"]} for r in records],
                sources=[{"name": r["title"], "url": r["publication_url"]} for r in records if r["publication_url"]],
            )  # fmt: skip
        if c["status"] == "UNKNOWN_ENTITY_MAPPING" and c["drug"]["status"] != "RESOLVED":
            return ask("R8", f'"{c["drug"]["input"]}" could not be matched to one medicine.')
    oral = [t for t in kg["meal_timing"] if t["status"] != "ROUTE_NOT_SUPPORTED_FOR_MEAL_TIMING"]
    if not oral:
        return Check(
            kind,
            "NOT_APPLICABLE",
            "The recorded medicine is not taken by mouth, so food evidence does not apply.",
            rule="R12",
        )
    names = ", ".join(t["medication"] for t in oral)
    return Check(
        kind, "PASSED", f"The exact product is confirmed for {names}, and the knowledge graph holds no "
        "human study of it "
        "with these ingredients. The graph covers only 8 medicines and a sample of studies, so this is not proof that "
        "there is no interaction.", rule="R5", limited=True,
        sources=[
            {"name": f"DailyMed label: {t['medication']}", "url": u}
            for t in oral for u in dict.fromkeys(r["source_url"] for r in t.get("rules", []))
        ],
    )  # fmt: skip


# ---- 4 Clinical limits (Dietary Reference Intakes, FR26) -----------------------------------------------------------


def _amount(value: float, unit: str) -> str:
    return f"{value:,.0f} {unit}"


def clinical_limits(
    snapshot: Mapping[str, Any], meal: Mapping[str, Total], today: Mapping[str, Total] | None, day: date, dri: Dri
) -> Check:
    """The day's logged meals plus this meal, against daily values. A meal is never given an invented share of a day.

    Blocking: sodium above the Chronic Disease Risk Reduction intake; energy above the person's highest estimated need
    when the goal is to lose or keep weight. Everything else is information (see `references`).
    """
    kind = "clinical_limits"
    conditions = snapshot.get("conditions", {}).get("items", [])
    if conditions:
        return Check(
            kind, "UNRESOLVED", f'"{", ".join(conditions)}" may need its own nutrient limit, and no sourced '
            'limit for it is '
            "on file.", scope="person",
        )  # fmt: skip
    person = snapshot.get("person", {})
    if person.get("pregnancy") in PREGNANCY:
        return Check(
            kind, "UNRESOLVED", f"You recorded that you are {person['pregnancy']}. The daily reference values on file "
            "are not for that, so no meal can be compared with them. A doctor or dietitian can advise you.",
            scope="person",
        )  # fmt: skip
    age, sex = age_on(person.get("date_of_birth"), day), person.get("sex")
    if age is None:
        return Check(
            kind, "UNRESOLVED", "Your date of birth is missing, and the daily reference values depend on age.",
            ask=True, scope="person", fix="about",
        )  # fmt: skip
    limit = dri.find("sodium", "CDRR", age, sex)
    if limit is None or limit.upper is None:
        return Check(
            kind, "UNRESOLVED", "No sourced daily sodium level is on file for this age.", scope="person"
        )  # fmt: skip
    today = today or {}
    numbers: dict[str, Any] = {}

    def day_sum(key: str) -> tuple[float, float, bool, bool]:
        eaten, part = today.get(key), meal[key]
        return (
            float(eaten.value or 0) if eaten else 0.0,
            float(part.value or 0),
            eaten is None or eaten.complete,
            part.complete and part.value is not None,
        )

    failed, unresolved, passed = [], [], []
    sources = [limit.source()]
    comparisons: list[tuple[str, str, str, float, str]] = [
        ("sodium", "sodium", "mg", limit.upper, "the daily level of")
    ]
    energy_note = ""
    goals = [g["goal_type"] for g in snapshot.get("goals", [])]
    if any(g in WEIGHT_GOALS for g in goals):
        height, weight = person.get("height_cm"), person.get("weight_kg")
        if height is None or weight is None:
            return Check(
                kind, "UNRESOLVED", "Your height or weight is missing, and your weight goal needs them to "
                "estimate daily "
                "energy.", ask=True, scope="person", fix="about",
            )  # fmt: skip
        need = dri.highest_energy_need(age, sex, float(height), float(weight))
        if need is None:
            energy_note = "Energy was not compared: the equations on file are for adults of 19 and over."
        else:
            comparisons.append(("energy_kcal", "energy", "kcal", need[0], "your highest estimated daily need of"))
            sources.append(need[1].source())
    for key, label, unit, upper, phrase in comparisons:
        eaten, part, eaten_complete, part_complete = day_sum(key)
        total = eaten + part
        numbers[key] = {
            "meal": round(part, 1), "today": round(eaten, 1), "total": round(total, 1), "limit": round(upper, 1),
            "unit": unit, "complete": eaten_complete and part_complete,
        }  # fmt: skip
        if total > upper:
            already = eaten > upper
            failed.append(
                f"You have already logged {_amount(eaten, unit)} of {label} today, above {phrase} "
                f"{_amount(upper, unit)}."
                if already
                else f"With today's logged meals this would reach {_amount(total, unit)} of {label}, above {phrase} "
                f"{_amount(upper, unit)}."
            )
            numbers[key]["already_over"] = already
        elif not part_complete:
            unresolved.append((f"The {label} of this meal is not fully known.", "meal"))
        elif not eaten_complete:
            unresolved.append(
                (f"A food you logged today has no {label} value, so the day's total is unknown.", "person")
            )
        else:
            passed.append(
                f"With today's logged meals this makes {_amount(total, unit)} of {label}, within {phrase} "
                f"{_amount(upper, unit)}."
            )
    if failed:
        return Check(kind, "FAILED", " ".join(failed), sources=sources, numbers=numbers)
    if unresolved:
        scope: Literal["meal", "person"] = "meal" if any(s == "meal" for _, s in unresolved) else "person"
        text = " ".join(t for t, _ in unresolved)
        return Check(kind, "UNRESOLVED", text, scope=scope, sources=sources, numbers=numbers)
    notes = [SALT_NOTE]
    if energy_note:
        notes.append(energy_note)
    if snapshot.get("conditions", {}).get("declared", "unknown") == "unknown":
        notes.append("Your health conditions are not filled in, so none were considered.")
    return Check(kind, "PASSED", " ".join(passed), notes=notes, sources=sources, numbers=numbers)


ENERGY_PER_GRAM = {"carbohydrate": 4.0, "protein": 4.0, "fat": 9.0}  # general Atwater factors


def references(meal: Mapping[str, Total], snapshot: Mapping[str, Any], day: date, dri: Dri) -> list[dict[str, Any]]:
    """Information only, never a check result: how this one meal sits beside the daily ranges."""
    person = snapshot.get("person", {})
    age, sex = age_on(person.get("date_of_birth"), day), person.get("sex")
    out: list[dict[str, Any]] = []
    if person.get("pregnancy") in PREGNANCY:
        return out
    grams = {k: meal[k] for k in ENERGY_PER_GRAM}
    if all(t.complete and t.value is not None for t in grams.values()):
        kcal = {k: float(t.value or 0) * ENERGY_PER_GRAM[k] for k, t in grams.items()}
        whole = sum(kcal.values())
        for k, part in kcal.items():
            ref = dri.find(k, "AMDR", age, sex)
            if ref is None or whole <= 0 or ref.lower is None or ref.upper is None:
                continue
            share = round(100 * part / whole)
            where = "below" if share < ref.lower else "above" if share > ref.upper else "within"
            out.append(
                {"nutrient": k, "kind": "AMDR", "value": share, "unit": "% of energy", "lower": ref.lower,
                 "upper": ref.upper, "status": where, "source": ref.source()}
            )  # fmt: skip
    for k, kind in (("fibre", "AI"), ("protein", "RDA")):
        ref, t = dri.find(k, kind, age, sex), meal[k]
        if ref is not None and t.complete and t.value is not None:
            out.append(
                {"nutrient": k, "kind": kind, "value": round(float(t.value), 1), "unit": "g", "lower": ref.lower,
                 "upper": None, "status": "part_of_day", "source": ref.source()}
            )  # fmt: skip
    need = energy_need(snapshot, day, dri)
    if need is not None and meal["energy_kcal"].complete and meal["energy_kcal"].value is not None:
        low, high, source, _ = need
        out.append(
            {"nutrient": "energy", "kind": "EER", "value": round(float(meal["energy_kcal"].value)), "unit": "kcal",
             "lower": round(low), "upper": round(high), "status": "part_of_day", "source": source}
        )  # fmt: skip
    return out


def energy_need(
    snapshot: Mapping[str, Any], day: date, dri: Dri
) -> tuple[float, float, dict[str, str], str | None] | None:
    """Estimated daily energy need: (lowest, highest, source, activity level used). Information only, never a limit.

    Uses the newest activity level recorded in the 7 days up to `day`; without one the range covers every level.
    """
    person = snapshot.get("person", {})
    if person.get("pregnancy") in PREGNANCY:
        return None
    days = snapshot.get("lifestyle", {}).get("days", {})
    first = (day - timedelta(days=6)).isoformat()
    level = next(
        (days[d]["activity_level"] for d in sorted(days, reverse=True)
         if first <= d <= day.isoformat() and days[d].get("activity_level")), None,
    )  # fmt: skip
    height, weight = person.get("height_cm"), person.get("weight_kg")
    need = dri.energy_need_range(
        age_on(person.get("date_of_birth"), day), person.get("sex"), float(height) if height else None,
        float(weight) if weight else None, level,
    )  # fmt: skip
    return None if need is None else (need[0], need[1], need[2].source(), level)


# ---- Verdict -------------------------------------------------------------------------------------------------------


def verdict(checks: Sequence[Check]) -> Verdict:
    bad = [c for c in checks if c.result not in OK]
    if not bad:
        return "RELEASED"
    if any(c.result == "FAILED" for c in bad):
        return "WITHHELD"
    if any(c.result == "ERROR" for c in bad):
        return "INCOMPLETE"
    if all(c.ask for c in bad):
        return "NEEDS_INFORMATION"
    return "WITHHELD"


def try_next(checks: Sequence[Check]) -> bool:
    """Could another meal end differently? Not when a tool failed, nor when only the person's own record is "
    "in the way."""
    bad = [c for c in checks if c.result not in OK]
    if any(c.result == "ERROR" for c in bad):
        return False
    return any(c.scope == "meal" for c in bad)
