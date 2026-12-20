"""INC-06 acceptance tests through the API, the job code, the database, the knowledge graph and the catalogue."""

import os
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, load_reference_data, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

API_DIR = Path(__file__).resolve().parents[1]
URL = "/api/v1/simulations"
PEANUT_MEAL = "Chicken salad with peanut dressing"


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ.copy())
    load_reference_data()
    from app.main import create_app

    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c
    clear_rate_limits()


class Queue:
    run = True
    down = False
    count = 0

    def enqueue(self, func_path: str, job_id: str, timeout_s: int, **kwargs: Any) -> None:
        from app.simulation import job

        assert func_path == "app.simulation.job.run_simulation"
        self.count += 1
        if self.down:
            raise ConnectionError("redis down")
        if self.run:
            t = threading.Thread(target=job.run_simulation, kwargs=kwargs)
            t.start()
            t.join()


@pytest.fixture(autouse=True)
def jobs(monkeypatch: pytest.MonkeyPatch) -> Queue:
    from app.jobs import queue

    q = Queue()
    monkeypatch.setattr(queue, "enqueue", q.enqueue)
    return q


def db_run(work: Any) -> Any:
    """Run `await work(session)` on its own engine."""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings

    async def go() -> Any:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                out = await work(db)
                await db.commit()
                return out
        finally:
            await engine.dispose()

    return asyncio.run(go())


@pytest.fixture(scope="module")
def catalogue(client: TestClient) -> dict[str, str]:
    from sqlalchemy import select

    from app.db.models import CatalogueMeal

    async def read(db: Any) -> dict[str, str]:
        rows = (await db.execute(select(CatalogueMeal))).scalars().all()
        return {m.name: str(m.catalogue_meal_id) for m in rows}

    return dict(db_run(read))


def person(client: TestClient, allergies: list[str] | None = None, **profile: Any) -> dict[str, str]:
    clear_rate_limits()
    headers: dict[str, str] = register(client)["headers"]
    body: dict[str, Any] = {
        "date_of_birth": "1996-05-01", "sex": "female", "height_cm": 165, "weight_kg": 62, "pregnancy": "no",
        "allergies": {"declared": "listed", "items": allergies} if allergies else {"declared": "none"},
        "conditions": {"declared": "none"},
    } | profile  # fmt: skip
    r = client.put("/api/v1/profile", json={k: v for k, v in body.items() if v is not None}, headers=headers | key())
    assert r.status_code == 200, r.text
    return headers


def log_meal(client: TestClient, h: dict[str, str], fdc_id: str, grams: float, when: datetime | None = None) -> str:
    from sqlalchemy import select

    from app.db.models import Food

    async def find(db: Any) -> str:
        return str(await db.scalar(select(Food.food_id).where(Food.source_id == fdc_id)))

    at = (when or datetime.now(UTC)).isoformat()
    body = {"meal_time": at, "meal_type": "lunch", "items": [{"food_id": db_run(find), "grams": grams}]}
    r = client.post("/api/v1/meals", json=body, headers=h | key())
    assert r.status_code == 201, r.text
    return str(r.json()["meal"]["meal_id"] if "meal" in r.json() else r.json()["meal_id"])


def simulate(client: TestClient, h: dict[str, str], a: tuple[str, str], b: tuple[str, str], **more: Any) -> Any:
    body = {"a": {"kind": a[0], "id": a[1]}, "b": {"kind": b[0], "id": b[1]},
            "local_time": datetime.now(UTC).isoformat()} | more  # fmt: skip
    r = client.post(URL, json=body, headers=h | key())
    assert r.status_code == 202, r.text
    return r.json()


def test_what_if_for_a_logged_meal_changes_nothing(client: TestClient, catalogue: dict[str, str]) -> None:
    h = person(client)
    meal = log_meal(client, h, "169757", 250)
    other = next(v for k, v in catalogue.items() if k != PEANUT_MEAL)
    before = [client.get(u, headers=h).json() for u in (f"/api/v1/meals/{meal}", "/api/v1/twin")]
    out = simulate(client, h, ("logged", meal), ("catalogue", other))
    assert out["status"] == "done", out["message"]
    assert [client.get(u, headers=h).json() for u in (f"/api/v1/meals/{meal}", "/api/v1/twin")] == before

    assert out["a"]["name"].startswith("Your lunch") and out["b"]["kind"] == "catalogue"
    assert out["a"]["checks"] and out["b"]["checks"]  # the checks come first, for both
    assert out["day"]["other_meals"] == 0  # the meal being swapped is not counted twice
    energy = next(t for t in out["day"]["totals"] if t["key"] == "energy_kcal")
    assert energy["a"]["value"] == energy["meal_a"]["value"]
    assert len(out["day"]["compared"]) == 6 and all(c["source"]["url"] for c in out["day"]["compared"])
    w = out["weight"]
    assert w["status"] == "done" and len(w["options"]) == 7 and len(w["current"]["mid"]) == 85
    assert out["twin_version"] == out["current_twin_version"]
    for part in (out["day"], w, out["glycemic"]):
        m = part["model"]
        assert m["model_id"] and m["model_version"] and m["references"] and m["population"] and m["uncertainty"]
        assert m["assumptions"]
    text = str(out).casefold()
    assert "you will" not in text and " safe" not in text


def test_stored_input_gives_the_same_output_again(client: TestClient, catalogue: dict[str, str]) -> None:
    from sqlalchemy import select

    from app.db.models import SimulationRun
    from app.simulation.service import replay

    h = person(client)
    ids = list(catalogue.values())
    out = simulate(client, h, ("catalogue", ids[0]), ("catalogue", ids[1]))

    async def runs(db: Any) -> Any:
        q = select(SimulationRun).where(SimulationRun.scenario_id == uuid.UUID(out["scenario_id"]))
        return list((await db.scalars(q)).all())

    stored = db_run(runs)
    assert out["status"] == "done", out["message"]
    assert {r.kind for r in stored} == {"day_effect", "weight_trajectory", "glycemic_load"}
    for r in stored:
        assert r.state_id and r.model_id and r.model_version and r.inputs
        assert replay(r) == r.outputs


def test_alternative_with_a_recorded_allergen_is_not_simulated(client: TestClient, catalogue: dict[str, str]) -> None:
    h = person(client, ["peanuts"])
    meal = log_meal(client, h, "169757", 200)
    out = simulate(client, h, ("logged", meal), ("catalogue", catalogue[PEANUT_MEAL]))
    assert out["status"] == "blocked" and out["b"]["outcome"] == "blocked"
    assert "peanut" in out["message"].casefold()
    assert out["day"] is out["weight"] is out["glycemic"] is None


@pytest.mark.parametrize(
    ("profile", "code"),
    [
        ({"date_of_birth": "2010-01-01"}, "under_18"),
        ({"pregnancy": "pregnant"}, "pregnant"),
        ({"pregnancy": None}, "pregnancy_unknown"),
        ({"sex": "other", "pregnancy": None}, "sex_not_covered"),
        ({"weight_kg": None}, "weight_missing"),
    ],
)
def test_outside_the_tested_population(
    client: TestClient, catalogue: dict[str, str], profile: dict[str, Any], code: str
) -> None:
    h = person(client, **profile)
    meal = log_meal(client, h, "169757", 200)
    other = next(v for k, v in catalogue.items() if k != PEANUT_MEAL)
    out = simulate(client, h, ("logged", meal), ("catalogue", other))
    if code == "pregnant":  # no reference values on file, so the day is not compared either
        assert out["a"]["outcome"] != "checks_passed"
    assert out["status"] == "done", out["message"]
    assert out["weight"]["status"] == "not_run" and out["weight"]["current"] is None
    assert code in [r["code"] for r in out["weight"]["reasons"]]
    assert out["glycemic"]["a"]["load"] is not None  # the other parts still work
    if code == "pregnant":
        assert out["day"]["compared"] == [] and out["day"]["references_note"]


def test_later_weights_are_compared_with_the_forecast(client: TestClient, catalogue: dict[str, str]) -> None:
    from sqlalchemy import update

    from app.db.models import SimulationScenario

    h = person(client)
    meal = log_meal(client, h, "169757", 300)
    other = next(v for k, v in catalogue.items() if k != PEANUT_MEAL)
    sid = simulate(client, h, ("logged", meal), ("catalogue", other))["scenario_id"]
    start = datetime.now(UTC).date() - timedelta(days=20)

    async def age_it(db: Any) -> None:  # as if it was run 20 days ago
        sc = await db.get(SimulationScenario, uuid.UUID(sid))
        request = {**sc.request, "local_date": start.isoformat()}
        await db.execute(
            update(SimulationScenario).where(SimulationScenario.scenario_id == sc.scenario_id).values(request=request)
        )

    db_run(age_it)
    w = client.get(f"{URL}/{sid}", headers=h).json()["weight"]
    assert [m["kg"] for m in w["measurements"]] == [62]  # the profile weight, logged today
    assert w["current_measured"]["count"] == 1 and w["current_measured"]["mean_absolute_error_kg"] is not None
    assert all(o["measured"]["count"] == 1 for o in w["options"])


def test_save_list_and_ownership(client: TestClient, catalogue: dict[str, str]) -> None:
    h = person(client)
    meal = log_meal(client, h, "169757", 200)
    other = next(v for k, v in catalogue.items() if k != PEANUT_MEAL)
    sid = simulate(client, h, ("logged", meal), ("catalogue", other))["scenario_id"]
    for times in (3, 4):  # saving again updates the same comparison
        r = client.post(f"{URL}/{sid}/save", json={"times_per_week": times, "weeks": 8}, headers=h | key())
        assert r.status_code == 201, r.text
    rows = client.get(f"{URL}/comparisons", headers=h).json()
    assert [(x["scenario_id"], x["times_per_week"], x["weeks"]) for x in rows] == [(sid, 4, 8)]
    stranger = person(client)
    assert client.get(f"{URL}/{sid}", headers=stranger).status_code == 404
    assert client.get(f"{URL}/comparisons", headers=stranger).json() == []
    body = {"a": {"kind": "logged", "id": meal}, "b": {"kind": "catalogue", "id": other},
            "local_time": datetime.now(UTC).isoformat()}  # fmt: skip
    assert client.post(URL, json=body, headers=stranger | key()).status_code == 404
    assert client.get(f"{URL}/{sid}").status_code == 401


def test_retry_runs_once_and_failures_are_plain(client: TestClient, catalogue: dict[str, str], jobs: Queue) -> None:
    h = person(client)
    a, b = list(catalogue.values())[:2]
    body = {"a": {"kind": "catalogue", "id": a}, "b": {"kind": "catalogue", "id": b},
            "local_time": datetime.now(UTC).isoformat()}  # fmt: skip
    k = key()
    first, again = (client.post(URL, json=body, headers=h | k).json() for _ in range(2))
    assert first["scenario_id"] == again["scenario_id"] and jobs.count == 1
    same = body | {"b": body["a"]}
    assert client.post(URL, json=same, headers=h | key()).status_code == 422
    jobs.down = True
    out = client.post(URL, json=body, headers=h | key()).json()
    assert out["status"] == "failed" and "not reachable" in out["message"]
    assert client.post(f"{URL}/{out['scenario_id']}/save", json={"times_per_week": 1, "weeks": 4},
                       headers=h | key()).status_code == 409  # fmt: skip


def test_pregnancy_answer_is_kept_versioned_and_blank_stays_unknown(client: TestClient) -> None:
    h = person(client, pregnancy=None)
    assert client.get("/api/v1/profile", headers=h).json()["pregnancy"] == "unknown"
    before = client.get("/api/v1/twin", headers=h).json()["current_version"]
    r = client.put("/api/v1/profile", json={"pregnancy": "breastfeeding"}, headers=h | key())
    assert r.status_code == 200
    assert client.get("/api/v1/profile", headers=h).json()["pregnancy"] == "breastfeeding"
    assert client.get("/api/v1/twin", headers=h).json()["current_version"] == before + 1
