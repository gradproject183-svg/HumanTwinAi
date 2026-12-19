"""MVP extension tables: simulation_run, job, audit_event, idempotency_key (docs/plan/05_DATA_MODEL.md)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk
from app.db.models.enums import JOB_STATUSES, SCENARIO_STATUSES, SIMULATION_KINDS, one_of


class SimulationScenario(Base):
    """One "what if": meal A against meal B on one twin version (INC-06). Its model runs point to it."""

    __tablename__ = "simulation_scenario"
    __table_args__ = (
        one_of("status", SCENARIO_STATUSES),
        UniqueConstraint("user_id", "request_id", name="uq_simulation_scenario_user_request"),
    )

    scenario_id: Mapped[uuid_pk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.user_id", ondelete="CASCADE"), index=True)
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("twin_state.state_id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    request_id: Mapped[str] = mapped_column(String(128))
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)  # what the user chose
    meals: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # both meals as they were, with their safety checks
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SimulationRun(Base):
    __tablename__ = "simulation_run"
    __table_args__ = (
        one_of("kind", SIMULATION_KINDS),
        UniqueConstraint("scenario_id", "kind", name="uq_simulation_run_scenario_kind"),
    )

    run_id: Mapped[uuid_pk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.user_id", ondelete="CASCADE"), index=True)
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("twin_state.state_id"))
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("simulation_scenario.scenario_id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(40))
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    outputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model_id: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (one_of("status", JOB_STATUSES),)

    job_id: Mapped[uuid_pk]
    kind: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)  # owner check (NFR07)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Who did what to which record, without personal content (NFR08)."""

    __tablename__ = "audit_event"

    audit_id: Mapped[uuid_pk]
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IdempotencyKey(Base):
    __tablename__ = "idempotency_key"
    __table_args__ = (UniqueConstraint("user_id", "endpoint", "key", name="uq_idempotency_user_endpoint_key"),)

    idempotency_id: Mapped[uuid_pk]
    key: Mapped[str] = mapped_column(String(128))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    endpoint: Mapped[str] = mapped_column(String(200))
    response_hash: Mapped[str | None] = mapped_column(String(64))
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
