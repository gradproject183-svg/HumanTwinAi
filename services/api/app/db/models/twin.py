"""ERD-1 digital twin group: digital_twin, twin_state, twin_state_source, meal_comparison."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, uuid_pk


class DigitalTwin(Timestamps, Base):
    __tablename__ = "digital_twin"

    twin_id: Mapped[uuid_pk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.user_id", ondelete="CASCADE"), unique=True)
    current_version: Mapped[int] = mapped_column(Integer, default=0)


class TwinState(Base):
    __tablename__ = "twin_state"
    __table_args__ = (UniqueConstraint("twin_id", "version", name="uq_twin_state_twin_version"),)

    state_id: Mapped[uuid_pk]
    twin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digital_twin.twin_id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # MVP extensions: reproduce the exact state a recommendation/simulation used (FR35, NFR11)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reason: Mapped[str | None] = mapped_column(Text)


class TwinStateSource(Base):
    __tablename__ = "twin_state_source"

    source_id: Mapped[uuid_pk]
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("twin_state.state_id", ondelete="CASCADE"), index=True)
    record_type: Mapped[str] = mapped_column(String(40))
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class MealComparison(Timestamps, Base):
    __tablename__ = "meal_comparison"

    comparison_id: Mapped[uuid_pk]
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("twin_state.state_id", ondelete="CASCADE"), index=True)
    original: Mapped[dict[str, Any]] = mapped_column(JSONB)
    alternative: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # INC-06: the scenario it was saved from, and the view the user chose (times per week, weeks)
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("simulation_scenario.scenario_id", ondelete="CASCADE"), unique=True
    )
    settings: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
