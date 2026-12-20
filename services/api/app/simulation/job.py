"""RQ entry point for one simulation (NFR02). A failure or a timeout ends "failed" with a plain message."""

import asyncio
import logging
import time
import uuid

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.common.errors import ApiError
from app.core.config import get_settings
from app.db.models import SimulationScenario
from app.simulation.service import run_scenario

log = logging.getLogger("humantwin.simulation")


async def _run(scenario_id: uuid.UUID) -> str:
    engine = create_async_engine(get_settings().database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    started = time.monotonic()
    try:
        try:
            async with sessions() as db:
                status = await asyncio.wait_for(run_scenario(db, scenario_id), get_settings().simulation_timeout_s)
        except Exception as exc:
            log.error("simulation failed", extra={"error": type(exc).__name__})  # no personal data in logs
            text = exc.message if isinstance(exc, ApiError) else "The simulation did not finish. Try again."
            async with sessions() as db:
                sc = await db.get(SimulationScenario, scenario_id)
                if sc is not None and sc.status == "queued":
                    sc.status, sc.message = "failed", f"{text} Your records are unchanged."
                    await db.commit()
            status = "failed"
        log.info(
            "simulation finished",
            extra={"scenario_id": str(scenario_id), "status": status,
                   "latency_ms": round(1000 * (time.monotonic() - started))},
        )  # fmt: skip
        return status
    finally:
        await engine.dispose()


def run_simulation(scenario_id: str) -> dict[str, str]:
    return {"status": asyncio.run(_run(uuid.UUID(scenario_id)))}
