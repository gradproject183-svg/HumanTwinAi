"""ERD-1 profile group: user, health_profile, allergy, health_condition, goal, preference, lab_result,
plus the INC-01 extensions (role, sessions, declared-status columns, history columns)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, uuid_pk
from app.db.models.enums import (
    ALLERGY_MATCH,
    DECLARED_STATUSES,
    GENDERS,
    PREFERENCE_TYPES,
    PREGNANCY_STATUSES,
    ROLES,
    one_of,
)


class User(Timestamps, Base):
    __tablename__ = "user"
    __table_args__ = (one_of("role", ROLES), one_of("gender", GENDERS))

    user_id: Mapped[uuid_pk]
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    date_of_birth: Mapped[date | None] = mapped_column(Date)  # unknown stays NULL, never a default
    gender: Mapped[str | None] = mapped_column(String(40))  # sex used by the energy/weight models
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    role: Mapped[str] = mapped_column(String(20), default="user", server_default="user")  # INC-01 extension


class Session(Base):
    """Refresh-token session (decision D46: Session is a class and a table). Only a hash of the token is stored."""

    __tablename__ = "session"

    session_id: Mapped[uuid_pk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.user_id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("session.session_id"))


class HealthProfile(Timestamps, Base):
    __tablename__ = "health_profile"
    __table_args__ = (
        one_of("allergies_declared", DECLARED_STATUSES),
        one_of("conditions_declared", DECLARED_STATUSES),
        one_of("pregnancy_status", PREGNANCY_STATUSES),
    )

    profile_id: Mapped[uuid_pk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.user_id", ondelete="CASCADE"), unique=True)
    budget: Mapped[str | None] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(200))
    # INC-01 extensions: blank means "unknown"; only an explicit "none" means none (CLAUDE.md rule 3)
    allergies_declared: Mapped[str] = mapped_column(String(10), default="unknown", server_default="unknown")
    conditions_declared: Mapped[str] = mapped_column(String(10), default="unknown", server_default="unknown")
    # INC-06: the weight model and the reference values on file do not cover pregnancy or breastfeeding
    pregnancy_status: Mapped[str] = mapped_column(String(20), default="unknown", server_default="unknown")


class Allergy(Timestamps, Base):
    __tablename__ = "allergy"
    __table_args__ = (one_of("match_status", ALLERGY_MATCH),)

    allergy_id: Mapped[uuid_pk]
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("health_profile.profile_id", ondelete="CASCADE"), index=True
    )
    allergen: Mapped[str] = mapped_column(String(200))
    # INC-01 extensions: KG allergen group (one of the 9) or UNSUPPORTED (rule R10); history
    kg_group: Mapped[str | None] = mapped_column(String(40))
    match_status: Mapped[str] = mapped_column(String(20), default="UNSUPPORTED", server_default="UNSUPPORTED")
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HealthCondition(Timestamps, Base):
    __tablename__ = "health_condition"

    condition_id: Mapped[uuid_pk]
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("health_profile.profile_id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # INC-01 extension: history


class Goal(Timestamps, Base):
    __tablename__ = "goal"

    goal_id: Mapped[uuid_pk]
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("health_profile.profile_id", ondelete="CASCADE"), index=True
    )
    goal_type: Mapped[str] = mapped_column(String(100))
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    effective_date: Mapped[date | None] = mapped_column(Date)
    # INC-01 extensions: the target's unit and period end (FR04 "target value or period"); history
    target_unit: Mapped[str | None] = mapped_column(String(40))
    target_date: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Preference(Timestamps, Base):
    __tablename__ = "preference"
    __table_args__ = (one_of("type", PREFERENCE_TYPES),)

    preference_id: Mapped[uuid_pk]
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("health_profile.profile_id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)  # mandatory rules block; others rank
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # INC-01 extension: history


class LabResult(Timestamps, Base):
    __tablename__ = "lab_result"

    lab_result_id: Mapped[uuid_pk]
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("health_profile.profile_id", ondelete="CASCADE"), index=True
    )
    test_name: Mapped[str] = mapped_column(String(200))
    value: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(40))  # units always explicit
    test_date: Mapped[date] = mapped_column(Date)
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("lab_result.lab_result_id"))  # history
