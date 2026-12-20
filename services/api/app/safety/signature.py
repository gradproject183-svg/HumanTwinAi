"""Check 5 and outdated detection (FR39): which parts of the twin a released recommendation rests on."""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from app.safety.checks import Check

# The legacy signature (allergies, allergy state, medicines, conditions, goal) plus the mandatory dietary rules and the
# date of birth, which selects the reference values.
LABELS = {
    "allergies": "your allergies",
    "medications": "your medicines",
    "conditions": "your health conditions",
    "goals": "your goal",
    "dietary_rule": "your dietary rules",
    "date_of_birth": "your date of birth",
}
_MEDICINE = ("name", "drug_id", "status", "route", "product_set_id", "end_date")
_GOAL = ("goal_type", "target_value", "target_unit", "target_date")


def signature(s: Mapping[str, Any]) -> dict[str, Any]:
    al, cond = s.get("allergies", {}), s.get("conditions", {})
    return {
        "allergies": [al.get("declared", "unknown"), [a["allergen"] for a in al.get("items", [])]],
        "medications": [[m.get(k) for k in _MEDICINE] for m in s.get("medications", [])],
        "conditions": [cond.get("declared", "unknown"), list(cond.get("items", []))],
        "goals": [[g.get(k) for k in _GOAL] for g in s.get("goals", [])],
        "dietary_rule": list(s.get("preferences", {}).get("dietary_rule", [])),
        "date_of_birth": s.get("person", {}).get("date_of_birth"),
    }


def changed_parts(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    a, b = signature(old), signature(new)
    return [LABELS[k] for k in LABELS if a[k] != b[k]]


def version_check(used: int, current: int) -> Check:
    """PASSED only when the version used is still the current one; otherwise every check runs again (CHANGED)."""
    if used == current:
        return Check("twin_version", "PASSED", f"Built on version {used} of your twin, which is the current one.",
                     numbers={"used": used, "current": current})  # fmt: skip
    return Check(
        "twin_version", "UNRESOLVED", f"Your record changed from version {used} to {current} during the "
        "check, so every "
        "check ran again on the new version.", numbers={"used": used, "current": current, "changed": True},
    )  # fmt: skip


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("oes"):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


_PLANT_MILK = re.compile(r"\b(coconut|soy|soya|almond|oat|rice)\s*milk\b(?!\s+chocolate)", re.IGNORECASE)


def without_plant_milk(name: str) -> str:
    """Coconut milk holds no milk, and the "grated meat" in its USDA name is coconut. Almond milk chocolate is milk."""
    name = _PLANT_MILK.sub(r"\1", name)
    return re.sub(r"\bgrated meat\b", "", name) if re.search(r"\bcoconut\b", name, re.IGNORECASE) else name


def mentions(term: str, names: Iterable[str]) -> bool:
    """Whole words, singular or plural: "egg" matches "Eggs, cooked" but never "Eggplant"."""
    words = re.findall(r"\w+", term.casefold())
    if not words:
        return False
    pattern = r"\W+".join(rf"{re.escape(_stem(w))}(?:e?s)?" for w in words)
    return any(re.search(rf"\b{pattern}\b", n.casefold()) for n in names)
