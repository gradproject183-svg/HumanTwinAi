"""Import every model so Base.metadata knows all tables (used by Alembic)."""

from app.db.models.profile import (
    Allergy,
    Goal,
    HealthCondition,
    HealthProfile,
    LabResult,
    Preference,
    Session,
    User,
)
from app.db.models.recommend import (
    AgentResult,
    Dietitian,
    Feedback,
    ProfessionalReview,
    Recommendation,
    RecommendationEvidence,
    RecommendedItem,
    SafetyCheck,
    SharingPermission,
)
from app.db.models.records import DailyRecord, Drug, FoodItem, Meal, MealAnalysis, Medication
from app.db.models.reference import (
    CatalogueMeal,
    CatalogueMealItem,
    Evidence,
    Food,
    FoodAlias,
    FoodNutrient,
    FoodPortion,
)
from app.db.models.system import AuditEvent, IdempotencyKey, Job, SimulationRun, SimulationScenario
from app.db.models.twin import DigitalTwin, MealComparison, TwinState, TwinStateSource

ERD1_TABLES = frozenset(
    {
        "user", "health_profile", "allergy", "health_condition", "goal", "preference", "lab_result",
        "meal", "food_item", "daily_record", "medication", "drug",
        "digital_twin", "twin_state", "twin_state_source", "meal_comparison",
        "recommendation", "recommended_item", "agent_result", "safety_check", "recommendation_evidence",
        "feedback", "professional_review", "sharing_permission", "dietitian",
        "food", "food_nutrient", "catalogue_meal", "catalogue_meal_item", "evidence",
    }
)  # fmt: skip
EXTENSION_TABLES = frozenset(
    {
        "simulation_run",
        "simulation_scenario",
        "job",
        "audit_event",
        "idempotency_key",
        "session",
        "food_portion",
        "food_alias",
        "meal_analysis",
    }
)

__all__ = [
    "ERD1_TABLES", "EXTENSION_TABLES",
    "AgentResult", "Allergy", "AuditEvent", "CatalogueMeal", "CatalogueMealItem", "DailyRecord", "Dietitian",
    "DigitalTwin", "Drug", "Evidence", "Feedback", "Food", "FoodAlias", "FoodItem", "FoodNutrient", "FoodPortion",
    "Goal", "HealthCondition", "MealAnalysis",
    "HealthProfile", "IdempotencyKey", "Job", "LabResult", "Meal", "MealComparison", "Medication", "Preference",
    "ProfessionalReview", "Recommendation", "RecommendationEvidence", "RecommendedItem", "SafetyCheck",
    "Session", "SharingPermission", "SimulationRun", "SimulationScenario", "TwinState", "TwinStateSource", "User",
]  # fmt: skip
