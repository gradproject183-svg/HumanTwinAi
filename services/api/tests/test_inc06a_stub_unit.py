"""Day-one C1 fixture tests; no services needed for these tests."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.simulation.fixtures import MODEL_ID, example_run
from app.simulation.schemas import DayEffectOut, GlycemicOut, RunIn, SimulationWeightOut


def body(kind: str = "day_effect", **kwargs: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "base": {"type": "custom", "items": [{"food_id": str(uuid4()), "grams": 100}]},
        "alternative": {"type": "custom", "items": [{"food_id": str(uuid4()), "grams": 100}]},
    } | kwargs


@pytest.mark.parametrize("kind", ["day_effect", "weight_trajectory", "glycemic_load"])
def test_fixture_is_reproducible_and_never_claims_assessment(kind: str) -> None:
    request = RunIn.model_validate(body(kind, times_per_week=1, weeks=4))
    run_id = uuid4()
    a, b = example_run(run_id, request, 3), example_run(run_id, request, 3)
    assert a.model_dump(mode="json") == b.model_dump(mode="json")
    assert a.mock and a.model.id == MODEL_ID and a.twin_version == 3
    assert a.inputs["used_for_model"] is False
    assert a.safety.alternative.status == "INCOMPLETE"
    assert not a.safety.alternative.checks
    match a.outputs:
        case DayEffectOut():
            assert a.outputs.nutrients[1].with_alternative is None
        case SimulationWeightOut():
            assert len(a.outputs.days) == len(a.outputs.current.mean) == 29
            assert a.outputs.mae_kg is None
        case GlycemicOut():
            assert a.outputs.base.gl is None
        case _:
            pytest.fail("A typed example output is required")


@pytest.mark.parametrize("values", [{"weeks": 3, "times_per_week": 5}, {"weeks": 4, "times_per_week": 22}, {}])
def test_invalid_weight_horizon_rejected(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        RunIn.model_validate(body("weight_trajectory", **values))


def test_invalid_custom_meal_rejected() -> None:
    with pytest.raises(ValidationError):
        RunIn.model_validate(body(base={"type": "custom", "items": []}))
