"""INC-06A contract C1: shared request and response types for the simulation API."""

from datetime import date as Date
from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Kind = Literal["day_effect", "weight_trajectory", "glycemic_load"]
MealKind = Literal["logged_meal", "catalogue_meal", "recommendation", "custom"]
RunStatus = Literal["queued", "running", "done", "blocked", "not_applicable", "error"]
NutrientStatus = Literal["below", "within", "above", "unknown"]
CheckStatus = Literal["PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR"]
GateStatus = Literal["RELEASED", "WITHHELD", "NEEDS_INFORMATION", "INCOMPLETE"]


class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    food_id: UUID
    grams: float = Field(gt=0, allow_inf_nan=False)


class SimulationMealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: MealKind
    id: UUID | None = None
    items: list[ItemIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_meal(self) -> Self:
        if self.type == "custom" and (not self.items or self.id is not None):
            raise ValueError("A custom meal needs items and no meal ID.")
        if self.type != "custom" and self.id is None:
            raise ValueError("Select a meal ID.")
        return self


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    base: SimulationMealIn
    alternative: SimulationMealIn
    times_per_week: int | None = Field(default=None, ge=1, le=21)
    weeks: Literal[4, 8, 12] | None = None
    date: Date | None = None

    @model_validator(mode="after")
    def validate_horizon(self) -> Self:
        if self.kind == "weight_trajectory" and (self.weeks is None or self.times_per_week is None):
            raise ValueError("Weight trajectory needs weeks and times_per_week.")
        return self


class LevelEligibility(BaseModel):
    ok: bool
    reasons: list[str] = Field(default_factory=list)


class EligibilityOut(BaseModel):
    level1: LevelEligibility
    level2: LevelEligibility
    level3: LevelEligibility
    twin_version: int
    mock: bool = Field(description="True only for a development contract fixture, not assessed eligibility.")


class RunAccepted(BaseModel):
    run_id: UUID
    job_id: UUID


class SimulationReferenceOut(BaseModel):
    label: str
    url: str


class ModelOut(BaseModel):
    id: str
    version: str
    name: str
    references: list[SimulationReferenceOut]
    population: str


class SimulationCheckOut(BaseModel):
    check: str
    result: CheckStatus
    rule_id: str | None
    detail: str


class MealChecks(BaseModel):
    status: GateStatus
    checks: list[SimulationCheckOut]


class SafetyOut(BaseModel):
    base: MealChecks
    alternative: MealChecks


class NutrientReference(BaseModel):
    low: float | None
    high: float | None
    kind: str
    source: str


class SimulationNutrientOut(BaseModel):
    key: str
    unit: str
    today_without: float | None
    with_base: float | None
    with_alternative: float | None
    reference: NutrientReference
    status_base: NutrientStatus
    status_alternative: NutrientStatus


class DayEffectOut(BaseModel):
    nutrients: list[SimulationNutrientOut]


class TrajectoryOut(BaseModel):
    mean: list[float]
    low: list[float]
    high: list[float]


class WeekOut(BaseModel):
    current: float
    change: float


class ObservationOut(BaseModel):
    date: Date
    kg: float


class SimulationWeightOut(BaseModel):
    days: list[int]
    current: TrajectoryOut
    change: TrajectoryOut
    at_weeks: dict[str, WeekOut]
    observations: list[ObservationOut]
    mae_kg: float | None


class GlycemicFoodOut(BaseModel):
    name: str
    gi: float | None
    available_carb_g: float | None
    gl: float | None
    source_row: str | None


class GlycemicMealOut(BaseModel):
    gl: float | None
    category: Literal["low", "medium", "high", "unknown"]
    foods: list[GlycemicFoodOut]


class GlycemicOut(BaseModel):
    base: GlycemicMealOut
    alternative: GlycemicMealOut


class RunOut(BaseModel):
    run_id: UUID
    kind: Kind
    status: RunStatus
    status_reason: str | None
    twin_version: int
    model: ModelOut
    inputs: dict[str, object]
    assumptions: list[str]
    unknowns: list[str]
    safety: SafetyOut
    outputs: DayEffectOut | SimulationWeightOut | GlycemicOut | None
    mock: bool = Field(description="True for synthetic contract fixtures; never a personal prediction.")


class ComparisonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    note: str | None = Field(default=None, max_length=500)


class ComparisonOut(BaseModel):
    comparison_id: UUID
    run_id: UUID
    note: str | None
    created_at: datetime
    mock: bool
