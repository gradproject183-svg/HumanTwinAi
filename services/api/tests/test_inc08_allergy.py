"""INC-08 (P8B): meals typed by hand ask the allergy question before they are saved, as photo meals do."""

import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.kg.bridge import KnowledgeGraph
from tests.helpers import clear_rate_limits, key, load_reference_data, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

API_DIR = Path(__file__).resolve().parents[1]
PEANUT_BUTTER, PITA, EGGS, RICE, LETTUCE = "172470", "174916", "172187", "169757", "169249"


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ.copy())
    load_reference_data()
    from app.main import create_app

    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c
    clear_rate_limits()


@pytest.fixture
def user(client: TestClient) -> dict[str, Any]:
    clear_rate_limits()
    return register(client)


def allergic_to(client: TestClient, user: dict[str, Any], *items: str) -> None:
    body = {"allergies": {"declared": "listed" if items else "none", "items": list(items)}}
    assert client.put("/api/v1/profile", json=body, headers=user["headers"]).status_code == 200


def meal(client: TestClient, user: dict[str, Any], *fdc: str, **extra: Any) -> dict[str, Any]:
    items = []
    for f in fdc:
        hits = client.get("/api/v1/foods/search", params={"q": f}, headers=user["headers"]).json()["results"]
        items.append({"food_id": hits[0]["food_id"], "grams": 50})
    return {"meal_time": (datetime.now(UTC) - timedelta(minutes=2)).isoformat(), "items": items} | extra


def post(client: TestClient, user: dict[str, Any], body: dict[str, Any], k: dict[str, str] | None = None) -> Any:
    return client.post("/api/v1/meals", json=body, headers=user["headers"] | (k or key()))


def saved_meals(client: TestClient, user: dict[str, Any]) -> list[Any]:
    out: list[Any] = client.get("/api/v1/meals", headers=user["headers"]).json()
    return out


@pytest.mark.parametrize(
    ("allergy", "fdc", "shown"),
    [("peanut", PEANUT_BUTTER, "Peanut"), ("wheat", PITA, "Wheat"), ("egg", EGGS, "Egg"), ("pita", PITA, "pita")],
)
def test_a_typed_food_with_the_allergen_is_named_and_not_saved(
    client: TestClient, user: dict[str, Any], allergy: str, fdc: str, shown: str
) -> None:
    allergic_to(client, user, allergy)
    r = post(client, user, meal(client, user, fdc, LETTUCE))
    assert (r.status_code, r.json()["code"]) == (409, "allergy_confirmation_needed"), r.text
    message = r.json()["message"]
    assert f"({shown})" in message.split("Not checked")[0]
    assert "Lettuce" in message.split("Not checked")[1]
    assert saved_meals(client, user) == []


def test_answering_saves_once_and_the_twin_records_the_answer(client: TestClient, user: dict[str, Any]) -> None:
    allergic_to(client, user, "peanut")
    k, body = key(), meal(client, user, PEANUT_BUTTER)
    assert post(client, user, body, k).status_code == 409
    confirmed = body | {"allergy_confirmed": True}
    first, retry = post(client, user, confirmed, k), post(client, user, confirmed, k)  # same key, as the app sends
    assert first.status_code == 201, first.text
    assert first.json() == retry.json() and len(saved_meals(client, user)) == 1
    newest = client.get("/api/v1/twin/versions", headers=user["headers"]).json()[0]
    assert newest["reason"] == "Meal added (allergy question answered)"


@pytest.mark.parametrize("allergy", ["peanut", "kiwi"])  # kiwi: an allergy the graph does not cover
def test_a_food_with_no_match_is_not_called_cleared(client: TestClient, user: dict[str, Any], allergy: str) -> None:
    allergic_to(client, user, allergy)
    r = post(client, user, meal(client, user, RICE))
    assert (r.status_code, r.json()["code"]) == (409, "allergy_confirmation_needed")
    assert "Not checked for" in r.json()["message"] and "may contain" not in r.json()["message"]


def test_no_allergies_saves_without_a_question(client: TestClient, user: dict[str, Any]) -> None:
    allergic_to(client, user)
    assert post(client, user, meal(client, user, PEANUT_BUTTER)).status_code == 201


def test_the_question_still_comes_when_the_graph_is_down(
    client: TestClient, user: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    allergic_to(client, user, "peanut", "wheat")
    monkeypatch.setattr("app.meals.allergy.get_kg", lambda: KnowledgeGraph(Path("/nowhere")))
    r = post(client, user, meal(client, user, PEANUT_BUTTER, PITA, RICE))
    assert r.status_code == 409
    flagged, unchecked = r.json()["message"].split("Not checked")
    assert "(Peanut)" in flagged and "(Wheat)" in flagged and "Rice" in unchecked


def test_a_correction_asks_only_about_new_foods(client: TestClient, user: dict[str, Any]) -> None:
    allergic_to(client, user, "peanut")
    made = post(client, user, meal(client, user, RICE, allergy_confirmed=True)).json()["meal"]["meal_id"]

    def put(meal_id: str, body: dict[str, Any]) -> Any:
        return client.put(f"/api/v1/meals/{meal_id}", json=body, headers=user["headers"] | key())

    grams = meal(client, user, RICE)
    grams["items"][0]["grams"] = 80
    same_food = put(made, grams)
    assert same_food.status_code == 200, same_food.text
    newest = same_food.json()["meal"]["meal_id"]
    added = put(newest, meal(client, user, RICE, PEANUT_BUTTER))
    assert (added.status_code, added.json()["code"]) == (409, "allergy_confirmation_needed")
    assert "(Peanut)" in added.json()["message"] and "Rice" not in added.json()["message"]
    assert put(newest, meal(client, user, RICE, PEANUT_BUTTER, allergy_confirmed=True)).status_code == 200


def test_a_food_added_by_hand_to_a_photo_meal_is_asked_about(client: TestClient, user: dict[str, Any]) -> None:
    allergic_to(client, user, "peanut")
    draft = client.post("/api/v1/photo-meals", headers=user["headers"] | key()).json()["draft_id"]
    url = f"/api/v1/photo-meals/{draft}/confirm"
    body = meal(client, user, PEANUT_BUTTER)
    r = client.post(url, json=body, headers=user["headers"] | key())
    assert (r.status_code, r.json()["code"]) == (409, "allergy_confirmation_needed"), r.text
    assert "(Peanut)" in r.json()["message"]
    ok = client.post(url, json=body | {"allergy_confirmed": True}, headers=user["headers"] | key())
    assert ok.status_code == 200, ok.text


def test_the_allergy_question_comes_before_the_duplicate_question(client: TestClient, user: dict[str, Any]) -> None:
    allergic_to(client, user, "peanut")
    body = meal(client, user, PEANUT_BUTTER)
    assert post(client, user, body | {"allergy_confirmed": True}).status_code == 201
    k = key()  # the same plate again: both questions apply, one after the other, with one key
    assert post(client, user, body, k).json()["code"] == "allergy_confirmation_needed"
    assert post(client, user, body | {"allergy_confirmed": True}, k).json()["code"] == "duplicate_meal"
    assert post(client, user, body | {"confirm_new": True}, k).json()["code"] == "allergy_confirmation_needed"
    assert post(client, user, body | {"allergy_confirmed": True, "confirm_new": True}, k).status_code == 201
    assert len(saved_meals(client, user)) == 2


@pytest.mark.parametrize("allergy", ["crustacean shellfish", "shrimp", "kiwi"])  # a group, own words, not covered
def test_an_old_suggestion_with_a_new_allergen_is_not_logged(
    client: TestClient, user: dict[str, Any], monkeypatch: pytest.MonkeyPatch, allergy: str
) -> None:
    from app.jobs import queue
    from app.recommend import job

    def now(func_path: str, job_id: str, timeout_s: int, **kwargs: Any) -> None:
        t = threading.Thread(target=job.run_recommendation, kwargs=kwargs)
        t.start()
        t.join()

    monkeypatch.setattr(queue, "enqueue", now)
    h = user["headers"]
    profile = {"date_of_birth": "1996-05-01", "sex": "female", "allergies": {"declared": "none"},
               "preferences": {"like": ["shrimp"]}}  # fmt: skip
    assert client.put("/api/v1/profile", json=profile, headers=h).status_code == 200
    at = datetime.now(UTC).isoformat()
    ask = {"meal_type": "lunch", "local_time": at}
    rec = client.post("/api/v1/recommendations", json=ask, headers=h | key()).json()["recommendation_id"]
    shown = client.get(f"/api/v1/recommendations/{rec}", headers=h).json()
    assert shown["status"] == "RELEASED" and "shrimp" in shown["meal"]["name"].lower(), shown["message"]

    allergic_to(client, user, allergy)
    url, answer = f"/api/v1/recommendations/{rec}/feedback", {"answer": "followed", "at": at, "add_to_log": True}
    r = client.post(url, json=answer, headers=h | key())
    assert (r.status_code, r.json()["code"]) == (409, "allergen_in_meal"), r.text
    assert saved_meals(client, user) == []
    assert client.post(url, json=answer | {"add_to_log": False}, headers=h | key()).status_code == 201
