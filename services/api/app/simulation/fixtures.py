"""Synthetic development-only C1 responses, not calculations or assessed meal checks."""

from uuid import UUID

from app.simulation.schemas import (
    DayEffectOut,
    GlycemicOut,
    MealChecks,
    ModelOut,
    NutrientReference,
    RunIn,
    RunOut,
    SafetyOut,
    SimulationNutrientOut,
    SimulationWeightOut,
    TrajectoryOut,
    WeekOut,
)

MODEL_ID = "simulation-contract-stub"
MODEL_VERSION = "0.1"
MOCK_NOTICE = "Development fixture only: no personal calculation or meal checks have been performed."


def example_output(body: RunIn) -> DayEffectOut | SimulationWeightOut | GlycemicOut:
    """Deterministic, explicitly synthetic values to verify UI bindings only."""
    if body.kind == "day_effect":
        return DayEffectOut(
            nutrients=[
                SimulationNutrientOut(
                    key="sodium", unit="mg", today_without=500, with_base=700,
                    with_alternative=650,
                    reference=NutrientReference(low=None, high=None, kind="fixture", source="Synthetic example"),
                    status_base="unknown", status_alternative="unknown",
                ),
                SimulationNutrientOut(
                    key="fibre", unit="g", today_without=None, with_base=None, with_alternative=None,
                    reference=NutrientReference(low=None, high=None, kind="fixture", source="Synthetic example"),
                    status_base="unknown", status_alternative="unknown",
                ),
            ]
        )  # fmt: skip
    if body.kind == "weight_trajectory":
        assert body.weeks is not None
        days = list(range(body.weeks * 7 + 1))
        trajectory = TrajectoryOut(mean=[70.0] * len(days), low=[69.5] * len(days), high=[70.5] * len(days))
        return SimulationWeightOut(
            days=days, current=trajectory, change=trajectory,
            at_weeks={str(w): WeekOut(current=70.0, change=70.0) for w in (4, 8, 12) if w <= body.weeks},
            observations=[], mae_kg=None,
        )  # fmt: skip
    return GlycemicOut.model_validate(
        {
            "base": {
                "gl": None,
                "category": "unknown",
                "foods": [
                    {"name": "Example food", "gi": None, "available_carb_g": None, "gl": None, "source_row": None}
                ],
            },
            "alternative": {"gl": None, "category": "unknown", "foods": []},
        }
    )


def example_run(run_id: UUID, body: RunIn, twin_version: int) -> RunOut:
    not_checked = MealChecks(status="INCOMPLETE", checks=[])
    return RunOut(
        run_id=run_id, kind=body.kind, status="done", status_reason=MOCK_NOTICE, twin_version=twin_version,
        model=ModelOut(
            id=MODEL_ID, version=MODEL_VERSION, name="Synthetic API fixture",
            population="Development only; no population assessed", references=[],
        ),
        inputs={"request": body.model_dump(mode="json"), "used_for_model": False},
        assumptions=[MOCK_NOTICE], unknowns=["No model, nutrient reference or meal check used."],
        safety=SafetyOut(base=not_checked, alternative=not_checked), outputs=example_output(body), mock=True,
    )  # fmt: skip
