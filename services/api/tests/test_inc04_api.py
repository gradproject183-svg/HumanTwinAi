"""INC-04 acceptance tests through the API, the job code, the database and the real knowledge graph and catalogue.

The queue runs the job in-process; everything else is real.
"""

import os
import re
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, load_reference_data, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

API_DIR = Path(__file__).resolve().parents[1]
URL = "/api/v1/recommendations"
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
    """Stands in for RQ. `before` runs just before the job, `run = False` leaves the request queued."""

    run = True
    down = False

    def enqueue(self, func_path: str, job_id: str, timeout_s: int, **kwargs: Any) -> None:
        import threading

        from app.recommend import job

        assert func_path == "app.recommend.job.run_recommendation" and timeout_s >= 60
        if self.down:
            raise ConnectionError("redis down")
        if self.run:
            t = threading.Thread(target=job.run_recommendation, kwargs=kwargs)
            t.start()
            t.join()


@pytest.fixture(autouse=True)
def jobs(monkeypatch: pytest.MonkeyPatch) -> Queue:
    from app.jobs import queue

    q = Queue()
    monkeypatch.setattr(queue, "enqueue", q.enqueue)
    return q


def person(client: TestClient, allergies: list[str] | None = None, **profile: Any) -> dict[str, str]:
    """An adult with an explicit "none" or the listed allergies, unless overridden."""
    clear_rate_limits()
    headers: dict[str, str] = register(client)["headers"]
    body: dict[str, Any] = {
        "date_of_birth": "1996-05-01", "sex": "female", "height_cm": 165, "weight_kg": 62,
        "allergies": {"declared": "listed", "items": allergies} if allergies else {"declared": "none"},
    } | profile  # fmt: skip
    save(client, headers, {k: v for k, v in body.items() if v is not None})
    return headers


def save(client: TestClient, headers: dict[str, str], body: dict[str, Any]) -> None:
    r = client.put("/api/v1/profile", json=body, headers=headers | key())
    assert r.status_code == 200, r.text


def now() -> str:
    return datetime.now(UTC).isoformat()


def ask(client: TestClient, headers: dict[str, str], meal_type: str | None = "lunch") -> dict[str, Any]:
    r = client.post(URL, json={"meal_type": meal_type, "local_time": now()}, headers=headers | key())
    assert r.status_code == 202, r.text
    return read(client, headers, r.json()["recommendation_id"])


def read(client: TestClient, headers: dict[str, str], rid: str) -> dict[str, Any]:
    r = client.get(f"{URL}/{rid}", headers=headers)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    own_words = [body["message"] or "", body["outdated_reason"] or ""]
    own_words += [c["text"] for c in body["checks"]] + [s["text"] for s in body["reasons"] + body["limitations"]]
    own_words += [c["rule_text"] or "" for c in body["checks"]]
    own_words += [c["reason"] for c in body["considered"]]
    assert not re.search(r"\b(un)?safe\b", " ".join(own_words), re.I)
    return body


def another(client: TestClient, headers: dict[str, str], rid: str) -> dict[str, Any]:
    r = client.post(f"{URL}/{rid}/alternative", json={"local_time": now()}, headers=headers | key())
    assert r.status_code == 202, r.text
    return read(client, headers, r.json()["recommendation_id"])


def rows(sql: str, **params: Any) -> list[Any]:
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.core.config import get_settings

    async def go() -> list[Any]:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with engine.begin() as c:
                result = await c.execute(text(sql), params)
                return list(result.all()) if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(go())


def results(rec: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    return {c["check_type"]: (c["result"], c["rule"]) for c in rec["checks"]}


def add_metformin(client: TestClient, headers: dict[str, str], product: bool) -> None:
    body: dict[str, Any] = {"name": "metformin", "route": "oral"}
    if product:
        found = client.get("/api/v1/medications/lookup", params={"name": "metformin"}, headers=headers).json()
        body["product_set_id"] = found["products"][0]["set_id"]
    r = client.post("/api/v1/medications", json=body, headers=headers | key())
    assert r.status_code == 201, r.text


def test_a_released_meal_carries_everything_it_rests_on(client: TestClient) -> None:
    h = person(client, preferences={"like": ["lentils"]})
    rec = ask(client, h)
    assert rec["status"] == "RELEASED" and rec["message"] is None
    assert {c["result"] for c in rec["checks"]} <= {"PASSED", "NOT_APPLICABLE"}
    assert [c["check_type"] for c in rec["checks"]] == [
        "foods_known", "allergies", "medicines", "clinical_limits", "twin_version"]  # fmt: skip
    assert rec["meal"]["items"] and rec["meal"]["totals"]["nutrients"] and rec["references"]
    assert any(s["basis"] == "twin:preferences.like" for s in rec["reasons"])
    assert any("reviewed" in s["text"] for s in rec["limitations"])
    assert any("Sodium" in s["name"] for s in rec["sources"])
    rid = rec["recommendation_id"]
    roles = {r[0] for r in rows("SELECT role FROM agent_result WHERE recommendation_id = :r", r=rid)}
    assert roles == {"coordinator", "nutrition_planner", "clinical_safety_checker", "lifestyle_advisor",
                     "preference_culture_advisor", "final_validator"}  # fmt: skip
    trace = rows("SELECT detail->'trace' FROM safety_check WHERE recommendation_id = :r AND check_type='foods_known'",
                 r=rid)  # fmt: skip
    assert trace and all("MATCH" in q["cypher"] for q in trace[0][0])
    linked = rows("SELECT count(*) FROM recommendation_evidence WHERE recommendation_id = :r", r=rid)[0][0]
    assert linked == len(rec["sources"])
    stored = rows("SELECT model_config FROM recommendation WHERE recommendation_id = :r", r=rid)[0][0]
    assert stored["language_model"] is None and stored["twin_version"] == rec["twin_version"]


def test_the_peanut_meal_is_blocked_by_rule_r1(client: TestClient) -> None:
    h = person(client, ["peanuts"], preferences={"like": ["peanut"]})
    rec = ask(client, h)
    assert rec["status"] == "RELEASED" and rec["meal"]["name"] != PEANUT_MEAL
    blocked = {c["meal"]: c["outcome"] for c in rec["considered"]}
    assert blocked[PEANUT_MEAL] == "BLOCKED"
    r1 = rows("SELECT detail->>'meal', result FROM safety_check WHERE recommendation_id = :r AND rule_id = 'R1'",
              r=rec["recommendation_id"])  # fmt: skip
    assert ("legacy-a-chicken-salad-peanut", "FAILED") in [tuple(x) for x in r1]


def test_metformin_needs_its_product_then_shows_the_label_timing(client: TestClient) -> None:
    h = person(client)
    add_metformin(client, h, product=False)
    rec = ask(client, h)
    assert rec["status"] == "NEEDS_INFORMATION" and rec["fix"] == "medications" and rec["meal"] is None
    assert results(rec)["medicines"] == ("UNRESOLVED", "R6")
    other = person(client)
    add_metformin(client, other, product=True)
    rec = ask(client, other)
    assert rec["status"] == "RELEASED" and results(rec)["medicines"] == ("PASSED", "R5")
    statement = rec["timing"][0]["statements"][0]
    assert "meals" in statement["text"] and statement["source_url"].startswith("https://dailymed.nlm.nih.gov/")


def test_blank_allergies_and_a_recorded_condition(client: TestClient) -> None:
    blank = ask(client, person(client, allergies=None) | {}, None)
    assert blank["status"] == "RELEASED"  # the helper's explicit "none"
    h = person(client)
    save(client, h, {"allergies": {"declared": "unknown"}})
    rec = ask(client, h)
    assert (rec["status"], rec["fix"]) == ("NEEDS_INFORMATION", "allergies")
    c = ask(client, person(client, conditions={"declared": "listed", "items": ["hypertension"]}))
    assert c["status"] == "WITHHELD" and results(c)["clinical_limits"][0] == "UNRESOLVED"


def test_knowledge_graph_off_is_incomplete_never_passed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.kg.bridge import KnowledgeGraph
    from app.recommend import service

    h = person(client, ["milk"])
    monkeypatch.setattr(service, "get_kg", lambda: KnowledgeGraph(Path("/nowhere")).open())
    rec = ask(client, h)
    assert rec["status"] == "INCOMPLETE" and rec["meal"] is None
    assert results(rec)["allergies"][0] == "ERROR" and "Try again" in rec["message"]


def test_another_option_uses_the_same_checks_and_never_repeats(client: TestClient) -> None:
    h = person(client, ["milk"])
    seen, rec = [], ask(client, h, "snack")
    while rec["status"] == "RELEASED":
        seen.append(rec["meal"]["name"])
        assert {c["result"] for c in rec["checks"]} <= {"PASSED", "NOT_APPLICABLE"}
        rec = another(client, h, rec["recommendation_id"])
        assert len(seen) < 15
    assert len(seen) == len(set(seen)) >= 2
    assert rec["status"] == "WITHHELD" and "no other meal" in rec["message"] and rec["alternative_to"]
    r = client.post(f"{URL}/{rec['recommendation_id']}/alternative", json={"local_time": now()}, headers=h | key())
    assert (r.status_code, r.json()["code"]) == (409, "nothing_to_replace")


def test_a_new_allergy_after_release_marks_it_outdated_and_keeps_it(client: TestClient) -> None:
    h = person(client)
    rec = ask(client, h)
    save(client, h, {"preferences": {"like": ["rice"]}})
    assert read(client, h, rec["recommendation_id"])["status"] == "RELEASED"  # a like changes nothing it rests on
    save(client, h, {"allergies": {"declared": "listed", "items": ["sesame"]}})
    old = read(client, h, rec["recommendation_id"])
    assert old["status"] == "OUTDATED" and "your allergies" in old["outdated_reason"]
    assert old["meal"] == rec["meal"] and old["twin_version"] == rec["twin_version"]
    assert old["created_at"] == rec["created_at"] and old["checks"] == rec["checks"]


def test_a_new_dislike_marks_only_meals_with_it_outdated(client: TestClient) -> None:
    h = person(client)
    rec = ask(client, h)
    save(client, h, {"preferences": {"dislike": ["not in this meal"]}})
    assert read(client, h, rec["recommendation_id"])["status"] == "RELEASED"
    save(client, h, {"preferences": {"dislike": [rec["meal"]["items"][0]["name"].split(",")[0]]}})
    assert "do not like" in read(client, h, rec["recommendation_id"])["outdated_reason"]


def log_salt(client: TestClient, h: dict[str, str], grams: int) -> None:
    hit = client.get("/api/v1/foods/search", params={"q": "feta"}, headers=h).json()["results"][0]
    r = client.post("/api/v1/meals", headers=h | key(), json={
        "meal_type": "breakfast", "meal_time": now(),
        "items": [{"food_id": hit["food_id"], "grams": grams}]})  # fmt: skip
    assert r.status_code == 201, r.text


def test_todays_meals_count_towards_the_daily_level(client: TestClient) -> None:
    h = person(client)
    rec = ask(client, h)
    log_salt(client, h, 300)  # feta, over 2,300 mg of sodium
    old = read(client, h, rec["recommendation_id"])
    assert old["status"] == "OUTDATED" and "sodium" in old["outdated_reason"]
    rec = ask(client, h)
    assert rec["status"] == "WITHHELD" and "already logged" in rec["message"]


def test_a_change_during_the_check_runs_everything_again(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """FR39: a peanut meal would win; a peanut allergy saved while the checks run must stop it."""
    from app.recommend.coordinator import Coordinator

    h = person(client, preferences={"like": ["peanut", "chicken"]})
    winner = ask(client, h)["meal"]["name"]
    assert "peanut" in winner.lower()
    rows("UPDATE recommendation SET created_at = now() - interval '9 days'")  # no variety penalty for the second ask
    original, calls = Coordinator.select, []

    def slow(self: Any, candidates: Any, ctx: Any) -> Any:
        out = original(self, candidates, ctx)
        calls.append(out.pick.name if out.pick else None)
        if len(calls) == 1:
            import asyncio

            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from app.core.config import get_settings
            from app.db.models import Allergy, HealthProfile
            from app.twin.service import record_change

            async def add() -> None:
                engine = create_async_engine(get_settings().database_url)
                async with AsyncSession(engine) as db:
                    p = await db.scalar(select(HealthProfile).where(HealthProfile.user_id == ctx.user_id))
                    assert p is not None
                    p.allergies_declared = "listed"
                    db.add(Allergy(allergy_id=uuid.uuid4(), profile_id=p.profile_id, allergen="peanut",
                                   kg_group="peanut", match_status="MATCHED"))  # fmt: skip
                    assert await record_change(db, ctx.user_id, "allergy added", []) is not None
                    await db.commit()
                await engine.dispose()

            asyncio.run(add())
        return out

    monkeypatch.setattr(Coordinator, "select", slow)
    rec = ask(client, h)
    assert calls[0] == winner and len(calls) == 2
    assert rec["status"] == "RELEASED" and "peanut" not in rec["meal"]["name"].lower()
    changed = rows("SELECT detail->'numbers' FROM safety_check WHERE recommendation_id = :r AND check_type = "
                   "'twin_version' AND result = 'UNRESOLVED'", r=rec["recommendation_id"])  # fmt: skip
    assert changed[0][0]["changed"] is True and changed[0][0]["current"] == rec["twin_version"]


def test_a_timeout_and_a_dead_queue_end_incomplete_with_a_retry(
    client: TestClient, jobs: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.recommend import job

    h = person(client)

    async def forever(*_: Any) -> str:
        raise TimeoutError

    with monkeypatch.context() as m:
        m.setattr(job, "generate", forever)
        rec = ask(client, h)
    assert rec["status"] == "INCOMPLETE" and "took too long" in rec["message"]
    jobs.down = True
    assert ask(client, h)["status"] == "INCOMPLETE"
    jobs.down, jobs.run = False, False
    rec = ask(client, h)
    assert rec["status"] == "REQUESTED"
    rows("UPDATE recommendation SET created_at = now() - interval '5 minutes' WHERE recommendation_id = :r",
         r=rec["recommendation_id"])  # fmt: skip
    assert read(client, h, rec["recommendation_id"])["status"] == "INCOMPLETE"


def test_requests_are_idempotent_owned_and_validated(client: TestClient) -> None:
    h, k, body = person(client), key(), {"meal_type": "dinner", "local_time": now()}
    first = client.post(URL, json=body, headers=h | k).json()
    later = body | {"local_time": now()}  # the retry of a lost answer carries a newer clock
    assert client.post(URL, json=later, headers=h | k).json() == first
    assert len(client.get(URL, headers=h).json()) == 1
    stranger = person(client)
    assert client.get(f"{URL}/{first['recommendation_id']}", headers=stranger).status_code == 404
    assert client.get(URL).status_code == 401
    assert client.post(URL, json=body, headers=h).status_code == 400
    far = client.post(URL, json={"local_time": "2020-01-01T10:00:00+02:00"}, headers=h | key())
    assert far.status_code == 422
    clear_rate_limits()
    fresh = register(client)["headers"]
    r = client.post(URL, json=body, headers=fresh | key())
    assert (r.status_code, r.json()["code"]) == (409, "profile_needed")


def test_a_meal_a_dietitian_rejected_is_not_offered_again(client: TestClient) -> None:
    h = person(client)
    rec = ask(client, h)
    ids = {"r": rec["recommendation_id"], "d": str(uuid.uuid4()), "p": str(uuid.uuid4()), "v": str(uuid.uuid4())}
    rows("INSERT INTO dietitian (dietitian_id, name, email) VALUES (:d, 'D', :e)", d=ids["d"], e=f"{ids['d']}@x.org")
    rows("INSERT INTO sharing_permission (permission_id, user_id, dietitian_id, status) SELECT :p, user_id, :d, "
         "'active' FROM recommendation WHERE recommendation_id = :r", p=ids["p"], d=ids["d"], r=ids["r"])  # fmt: skip
    rows("INSERT INTO professional_review (review_id, recommendation_id, dietitian_id, permission_id, "
    "decision, reason) "
         "VALUES (:v, :r, :d, :p, 'reject', 'x')", **ids)  # fmt: skip
    rec2 = ask(client, h)
    outcomes = {c["meal"]: c["outcome"] for c in rec2["considered"]}
    assert outcomes[rec["meal"]["name"]] == "REJECTED"
