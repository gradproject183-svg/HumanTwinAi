"""C1 development stub; real scientific models and checks are intentionally not linked yet."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.core.config import get_settings
from app.db.models import DigitalTwin, Job, MealComparison, SimulationRun, TwinState
from app.simulation.fixtures import MOCK_NOTICE, MODEL_ID, MODEL_VERSION, example_run
from app.simulation.schemas import (
    ComparisonIn,
    ComparisonOut,
    EligibilityOut,
    LevelEligibility,
    RunAccepted,
    RunIn,
    RunOut,
)
from app.twin.service import get_twin, latest_state


def development_only() -> None:
    settings = get_settings()
    if settings.app_env == "production" or not settings.simulation_enabled:
        raise ApiError(503, "simulation_unavailable", "Simulation is not available yet.")


router = APIRouter(prefix="/api/v1/simulation", tags=["simulation"], dependencies=[Depends(development_only)])
ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorBody} for c in (400, 401, 404, 409, 422, 503)}
Key = Annotated[str, Depends(require_idempotency_key)]


async def _owned_run(db: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> SimulationRun:
    row: SimulationRun | None = await db.scalar(
        select(SimulationRun).where(
            SimulationRun.run_id == run_id,
            SimulationRun.user_id == user_id,
            SimulationRun.model_id == MODEL_ID,
        )
    )
    if row is None:
        raise ApiError(404, "not_found", "No simulation run with this ID.")
    return row


@router.get("/eligibility", response_model=EligibilityOut, responses=ERRORS)
async def eligibility(me: Me, db: DB) -> EligibilityOut:
    """Synthetic eligibility shape for local UI development; no clinical eligibility assessment."""
    twin = await get_twin(db, me.user_id)
    await db.commit()
    return EligibilityOut(
        level1=LevelEligibility(ok=True),
        level2=LevelEligibility(ok=False, reasons=["not_assessed"]),
        level3=LevelEligibility(ok=True),
        twin_version=twin.current_version,
        mock=True,
    )


@router.post("/runs", status_code=202, response_model=RunAccepted, responses=ERRORS)
async def create_run(body: RunIn, me: Me, db: DB, key: Key) -> RunAccepted:
    """Persist a synthetic fixture and completed stub job. No meal lookup, model, or worker yet."""

    async def work() -> RunAccepted:
        twin = await get_twin(db, me.user_id)
        state = await latest_state(db, twin.twin_id)
        if state is None:
            raise ApiError(409, "profile_needed", "Fill in your profile first.")
        run_id, job_id = uuid.uuid4(), uuid.uuid4()
        resolved = body.model_copy(update={"date": body.date or datetime.now(UTC).date()})
        response = example_run(run_id, resolved, state.version)
        db.add(
            SimulationRun(
                run_id=run_id,
                user_id=me.user_id,
                state_id=state.state_id,
                kind=body.kind,
                inputs=resolved.model_dump(mode="json"),
                outputs=response.model_dump(mode="json"),
                model_id=MODEL_ID,
                model_version=MODEL_VERSION,
            )
        )
        db.add(
            Job(
                job_id=job_id,
                kind="simulation_stub",
                status="finished",
                user_id=me.user_id,
                result={"run_id": str(run_id), "mock": True},
                finished_at=datetime.now(UTC),
            )
        )
        return RunAccepted(run_id=run_id, job_id=job_id)

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /simulation/runs", key=key,
        payload=body.model_dump(mode="json"), model=RunAccepted, work=work,
    )  # fmt: skip


@router.get("/runs/{run_id}", response_model=RunOut, responses=ERRORS)
async def read_run(run_id: uuid.UUID, me: Me, db: DB) -> RunOut:
    """Retrieve only the signed-in owner's stored mock run."""
    row = await _owned_run(db, me.user_id, run_id)
    return RunOut.model_validate(row.outputs)


def _comparison_out(row: MealComparison) -> ComparisonOut:
    return ComparisonOut(
        comparison_id=row.comparison_id, run_id=uuid.UUID(row.original["stub_run_id"]),
        note=row.original.get("note"), created_at=row.created_at, mock=True,
    )  # fmt: skip


@router.post("/comparisons", status_code=201, response_model=ComparisonOut, responses=ERRORS)
async def save_comparison(body: ComparisonIn, me: Me, db: DB, key: Key) -> ComparisonOut:
    """Save a mock comparison separately from meal records and the twin."""

    async def work() -> ComparisonOut:
        run = await _owned_run(db, me.user_id, body.run_id)
        row = MealComparison(
            comparison_id=uuid.uuid4(),
            state_id=run.state_id,
            original={
                "stub_run_id": str(run.run_id),
                "meal": run.inputs["base"],
                "note": body.note,
                "mock": True,
                "notice": MOCK_NOTICE,
            },
            alternative={"meal": run.inputs["alternative"], "mock": True},
        )
        db.add(row)
        await db.flush()
        return _comparison_out(row)

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /simulation/comparisons", key=key,
        payload=body.model_dump(mode="json"), model=ComparisonOut, work=work,
    )  # fmt: skip


@router.get("/comparisons", response_model=list[ComparisonOut], responses=ERRORS)
async def list_comparisons(me: Me, db: DB) -> list[ComparisonOut]:
    """List only the signed-in owner's mock comparisons."""
    rows = await db.scalars(
        select(MealComparison)
        .join(TwinState, MealComparison.state_id == TwinState.state_id)
        .join(DigitalTwin, TwinState.twin_id == DigitalTwin.twin_id)
        .where(DigitalTwin.user_id == me.user_id, MealComparison.original["stub_run_id"].astext.is_not(None))
        .order_by(MealComparison.created_at.desc())
    )
    return [_comparison_out(row) for row in rows.all()]
