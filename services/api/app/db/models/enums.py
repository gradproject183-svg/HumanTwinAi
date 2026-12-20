"""Fixed vocabularies, stored as text with CHECK constraints (easy to extend in a migration)."""

from sqlalchemy import CheckConstraint

CHECK_RESULTS = ("PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR")  # CLAUDE.md rule 1
RECOMMENDATION_STATUSES = (  # SRS Table 3-21
    "REQUESTED",
    "CANDIDATE",
    "RELEASED",
    "WITHHELD",
    "NEEDS_INFORMATION",
    "INCOMPLETE",
    "OUTDATED",
)
MEAL_SOURCES = ("manual", "photo", "recommendation")  # INC-05: a suggestion the user says they ate
CONFIRMATION_STATUSES = ("draft", "predicted", "confirmed", "rejected")
ADHERENCE = ("followed", "partly", "declined")
REVIEW_DECISIONS = ("approve", "revise", "reject")
SHARING_STATUSES = ("active", "revoked")
JOB_STATUSES = ("queued", "started", "finished", "failed", "timeout")
SAFETY_CHECK_TYPES = ("foods_known", "allergies", "medicines", "clinical_limits", "twin_version")
AGENT_ROLES = (
    "coordinator",
    "nutrition_planner",
    "clinical_safety_checker",
    "lifestyle_advisor",
    "preference_culture_advisor",
    "final_validator",
)
SCENARIO_STATUSES = ("queued", "done", "blocked", "failed")  # blocked: a safety check FAILED or could not run
SIMULATION_KINDS = ("day_effect", "weight_trajectory", "glycemic_load")

# INC-01
ROLES = ("user", "dietitian")
GENDERS = ("female", "male", "other")
PREGNANCY_STATUSES = ("unknown", "no", "pregnant", "breastfeeding")  # INC-06; blank = unknown, never "no"
DECLARED_STATUSES = ("unknown", "none", "listed")  # blank = unknown; only an explicit "none" means none
ALLERGY_MATCH = ("MATCHED", "UNSUPPORTED")  # UNSUPPORTED = outside the KG's 9 groups (rule R10)
PREFERENCE_TYPES = ("like", "dislike", "dietary_rule", "cuisine", "availability")
MEDICATION_ROUTES = ("oral", "unknown", "ophthalmic", "otic", "topical", "injection")  # KG engine.py vocabulary
MEDICATION_MATCH = (
    "CONFIRMED",  # exact product confirmed (rule R6 satisfied)
    "NEEDS_PRODUCT",  # medicine recognised, exact product not chosen yet (R6)
    "UNRESOLVED",  # name not recognised or ambiguous (R8)
    "WRONG_PRODUCT",  # chosen product belongs to another medicine (R11)
    "NO_LABEL_COVERAGE",  # recognised medicine outside the KG's labelled pilot products
    "ROUTE_OUT_OF_SCOPE",  # non-oral route (R12)
)


def one_of(column: str, values: tuple[str, ...], name: str | None = None) -> CheckConstraint:
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name or f"{column}_allowed")


# INC-02
FOOD_DATA_TYPES = ("foundation_food", "sr_legacy_food")  # FDC data types we load
MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")
ALIAS_LANGUAGES = ("en", "ar", "arz")  # English, Arabic, Egyptian Arabic (Latin or Arabic script)
COST_LEVELS = ("low", "medium", "high")

# INC-03
ANALYSIS_STATUSES = ("queued", "running", "done", "unresolved")  # a failure always ends UNRESOLVED, never a result

# INC-05
DAILY_RECORD_TYPES = (
    "activity",
    "steps",
    "exercise",
    "energy_expenditure",  # always an estimate, kept apart from what the user observed (FR12)
    "sleep",
    "stress",
    "energy",
    "symptom",
    "routine",
    "weight",
)
ACTIVITY_LEVELS = ("inactive", "low_active", "active", "very_active")  # the Dietary Reference Intakes' categories
