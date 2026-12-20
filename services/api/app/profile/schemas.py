"""Profile request/response models (FR02-FR05, UI01). Blank stays unknown; only an explicit "none" means none."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

Declared = Literal["unknown", "none", "listed"]
Sex = Literal["female", "male", "other"]
Pregnancy = Literal["unknown", "no", "pregnant", "breastfeeding"]
GoalType = Literal["weight_loss", "weight_maintenance", "weight_gain", "glucose_control", "general_health"]
Name = Annotated[str, Field(max_length=100)]  # blanks are dropped by _clean, not refused


def _clean(items: list[str]) -> list[str]:
    """Trim, drop blanks and case-insensitive duplicates, keep the user's order and spelling."""
    seen: set[str] = set()
    out = []
    for raw in items:
        value = " ".join(raw.split())
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            out.append(value)
    return out


class DeclaredList(BaseModel):
    """`unknown` (not answered), `none` (explicitly none) or `listed` (at least one item)."""

    declared: Declared
    items: list[Name] = Field(default_factory=list, max_length=20)

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[str]) -> list[str]:
        return _clean(value)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.declared == "listed" and not self.items:
            raise ValueError("Add at least one item, or choose 'none' or 'unknown'.")
        if self.declared != "listed" and self.items:
            raise ValueError("Items can only be sent with declared = 'listed'.")
        return self


class PreferencesIn(BaseModel):
    """Each list given replaces that type. `dietary_rule` entries are mandatory rules (they block a meal);
    likes, dislikes, cuisines and availability only change the order of suitable meals."""

    like: list[Name] | None = Field(default=None, max_length=50)
    dislike: list[Name] | None = Field(default=None, max_length=50)
    dietary_rule: list[Name] | None = Field(default=None, max_length=20, examples=[["halal", "vegetarian"]])
    cuisine: list[Name] | None = Field(default=None, max_length=20)
    availability: list[Name] | None = Field(default=None, max_length=50)

    @field_validator("*")
    @classmethod
    def _items(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _clean(value)


class ProfileIn(BaseModel):
    """Send only the sections you change. A field sent as null becomes unknown again."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    date_of_birth: date | None = None
    sex: Sex | None = Field(default=None, description="Used by the energy and weight models")
    pregnancy: Pregnancy | None = Field(
        default=None, description="The weight model and the reference values do not cover pregnancy or breastfeeding"
    )
    height_cm: Decimal | None = Field(default=None, ge=50, le=272, max_digits=4, decimal_places=1)
    weight_kg: Decimal | None = Field(
        default=None, ge=20, le=400, max_digits=4, decimal_places=1, description="Adds a weight measurement"
    )
    weight_measured_at: datetime | None = None
    budget: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=200)
    allergies: DeclaredList | None = None
    conditions: DeclaredList | None = None
    preferences: PreferencesIn | None = None

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, value: date | None) -> date | None:
        if value is not None:
            today = date.today()
            if value > today:
                raise ValueError("Date of birth cannot be in the future.")
            if value.year < today.year - 120:
                raise ValueError("Check the year of birth.")
        return value

    @field_validator("weight_measured_at")
    @classmethod
    def _measured(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            value = value if value.tzinfo else value.replace(tzinfo=UTC)
            if value > datetime.now(UTC):
                raise ValueError("Measurement time cannot be in the future.")
        return value

    @model_validator(mode="after")
    def _not_null(self) -> Self:
        for field in ("name", "allergies", "conditions", "preferences", "weight_kg", "pregnancy"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null; leave it out to keep it.")
        return self


class AllergyOut(BaseModel):
    allergy_id: uuid.UUID
    allergen: str
    kg_group: str | None = Field(description="One of the knowledge graph's 9 allergen groups, or null")
    kg_group_name: str | None
    match_status: Literal["MATCHED", "UNSUPPORTED"]
    checkable: bool = Field(description="False: outside the 9 groups, so no check can clear it (rule R10)")


class ConditionOut(BaseModel):
    condition_id: uuid.UUID
    name: str


class PreferenceOut(BaseModel):
    preference_id: uuid.UUID
    value: str
    is_mandatory: bool


class WeightOut(BaseModel):
    record_id: uuid.UUID
    value_kg: float
    measured_at: datetime


class GoalIn(BaseModel):
    goal_type: GoalType
    target_value: Decimal | None = Field(default=None, ge=0, max_digits=9, decimal_places=3)
    target_unit: str | None = Field(default=None, min_length=1, max_length=40, examples=["kg"])
    effective_date: date | None = Field(default=None, description="Defaults to today")
    target_date: date | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.target_value is not None and not self.target_unit:
            raise ValueError("Give the unit of the target value.")
        start = self.effective_date or date.today()
        if self.target_date is not None and self.target_date < start:
            raise ValueError("The target date must be after the start date.")
        return self


class GoalOut(BaseModel):
    goal_id: uuid.UUID
    goal_type: str
    target_value: float | None
    target_unit: str | None
    effective_date: date | None
    target_date: date | None


class LabIn(BaseModel):
    test_name: str = Field(min_length=1, max_length=200, examples=["HbA1c"])
    value: Decimal = Field(max_digits=14, decimal_places=4)
    unit: str = Field(min_length=1, max_length=40, examples=["%"])
    test_date: date

    @field_validator("test_date")
    @classmethod
    def _past(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("The test date cannot be in the future.")
        return value


class LabOut(BaseModel):
    lab_result_id: uuid.UUID
    test_name: str
    value: float
    unit: str
    test_date: date


class TwinRef(BaseModel):
    current_version: int
    updated_at: datetime | None


class ConflictOut(BaseModel):
    """A food recorded both as liked and as an allergen. The allergy rule applies until the user changes one."""

    food: str
    allergen: str


class ProfileOut(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    date_of_birth: date | None
    sex: Sex | None
    pregnancy: Pregnancy
    height_cm: float | None
    weight: WeightOut | None
    budget: str | None
    location: str | None
    allergies_declared: Declared
    allergies: list[AllergyOut]
    conditions_declared: Declared
    conditions: list[ConditionOut]
    preferences: dict[str, list[PreferenceOut]]
    goals: list[GoalOut]
    labs: list[LabOut]
    conflicts: list[ConflictOut] = Field(description="Liked foods that match a recorded allergy; the user decides")
    unknown: list[str] = Field(description="Profile fields not given yet; they stay unknown, never zero")
    twin: TwinRef


class SavedOut(BaseModel):
    """Result of a change: the saved record (if any), the profile and the twin version it created (or null)."""

    twin_version: int | None = Field(description="New twin version, or null when nothing changed")
    profile: ProfileOut


class GoalSavedOut(SavedOut):
    goal: GoalOut


class LabSavedOut(SavedOut):
    lab: LabOut
