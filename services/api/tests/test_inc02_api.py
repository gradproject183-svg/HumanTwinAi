"""INC-02 acceptance tests: foods, meals by hand, totals, history, the twin's intake and the meal catalogue.

Runs against the committed FDC subset (data/fdc/subset) and the real catalogue files, in the test database.
"""

import os
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, load_reference_data, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

API_DIR = Path(__file__).resolve().parents[1]
REPORT: dict[str, Any] = {}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ.copy())
    REPORT["catalogue"] = load_reference_data()
    from app.main import create_app

    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c
    clear_rate_limits()


@pytest.fixture
def user(client: TestClient) -> dict[str, Any]:
    clear_rate_limits()
    return register(client)


FOOD_IDS: dict[str, str] = {}


def food(client: TestClient, user: dict[str, Any], fdc_id: str) -> str:
    if fdc_id not in FOOD_IDS:
        r = client.get("/api/v1/foods/search", params={"q": fdc_id}, headers=user["headers"])
        assert r.status_code == 200, r.text
        hits = r.json()["results"]
        assert len(hits) == 1 and hits[0]["fdc_id"] == fdc_id and hits[0]["match"] == "fdc_id"
        FOOD_IDS[fdc_id] = hits[0]["food_id"]
    return FOOD_IDS[fdc_id]


def items(client: TestClient, user: dict[str, Any], *pairs: tuple[str, float]) -> list[dict[str, Any]]:
    return [{"food_id": food(client, user, f), "grams": g} for f, g in pairs]


def nutrient(totals: dict[str, Any], k: str) -> dict[str, Any]:
    found: dict[str, Any] = next(n for n in totals["nutrients"] if n["key"] == k)
    return found


def when(days_ago: int = 0, minutes_ago: int = 1, offset_hours: int = 0) -> str:
    """A meal time in the past, written with the phone's offset (always earlier than now, so never "future")."""
    t = datetime.now(UTC) - timedelta(days=days_ago, minutes=minutes_ago)
    return t.astimezone(timezone(timedelta(hours=offset_hours))).isoformat()


def add(client: TestClient, user: dict[str, Any], body: dict[str, Any], k: dict[str, str] | None = None) -> Any:
    return client.post("/api/v1/meals", json=body, headers=user["headers"] | (k or key()))


# Hand calculations: FDC SR Legacy values per 100 g (from the FDC records named) x grams / 100, summed, then rounded
# once to one decimal (half up). E.g. meal A energy = 165 x 1.2 + 15 x 0.8 + 598 x 0.3 = 198 + 12 + 179.4 = 389.4.
CHICKEN, LETTUCE, PEANUT_BUTTER, RICE, VEG = "171477", "169249", "172470", "169757", "170472"
FAVA, OLIVE_OIL, PITA, EGGS, BREAD, LENTILS = "173753", "171413", "174916", "172187", "172688", "172421"
CANOLA_FOUNDATION = "748278"  # FDC Foundation "Oil, canola": FDC reports no energy, protein or carbohydrate
HAND = {
    "legacy meal A": (
        [(CHICKEN, 120), (LETTUCE, 80), (PEANUT_BUTTER, 30)],
        {"energy_kcal": 389.4, "protein": 45.0, "carbohydrate": 9.0, "fat": 19.8, "fibre": 2.5, "sodium": 116.3},
    ),
    "legacy meal B": (
        [(CHICKEN, 120), (RICE, 150), (VEG, 150)],
        {"energy_kcal": 490.5, "protein": 45.5, "carbohydrate": 61.9, "fat": 4.9, "fibre": 7.2, "sodium": 142.8},
    ),
    "ful with bread": (
        [(FAVA, 200), (OLIVE_OIL, 10), (PITA, 60)],
        {"energy_kcal": 465.6, "protein": 21.1, "carbohydrate": 72.8, "fat": 11.8, "fibre": 14.5, "sodium": 262.8},
    ),
    "legacy meal D": (
        [(EGGS, 120), (BREAD, 60), (LETTUCE, 80)],
        {"energy_kcal": 342.0, "protein": 20.5, "carbohydrate": 29.9, "fat": 15.4, "fibre": 4.6, "sodium": 469.4},
    ),
    "rice and lentils": (
        [(RICE, 158), (LENTILS, 150)],
        {"energy_kcal": 379.4, "protein": 17.8, "carbohydrate": 74.7, "fat": 1.0, "fibre": 12.5, "sodium": 4.6},
    ),
}


# ---- Calculation (FR10, FR11) --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(HAND))
def test_known_meals_match_hand_calculations(client: TestClient, user: dict[str, Any], name: str) -> None:
    pairs, expected = HAND[name]
    body = {"items": items(client, user, *pairs)}
    preview = client.post("/api/v1/meals/preview", json=body, headers=user["headers"])
    assert preview.status_code == 200, preview.text
    saved = add(client, user, body | {"meal_time": when(), "meal_type": "lunch"})
    assert saved.status_code == 201, saved.text
    for totals in (preview.json()["totals"], saved.json()["meal"]["totals"]):
        assert totals["complete"] is True
        for k, v in expected.items():
            n = nutrient(totals, k)
            assert (n["value"], n["complete"], n["missing_from"]) == (v, True, []), (name, k)


def test_portion_converts_to_grams(client: TestClient, user: dict[str, Any]) -> None:
    rice = food(client, user, RICE)
    detail = client.get(f"/api/v1/foods/{rice}", headers=user["headers"]).json()
    cup = next(p for p in detail["portions"] if p["label"] == "1 cup")
    assert cup["gram_weight"] == 158.0
    body = {
        "items": [{"food_id": rice, "portion_id": cup["portion_id"], "quantity": 1}]
        + items(client, user, (LENTILS, 150))
    }
    r = client.post("/api/v1/meals/preview", json=body, headers=user["headers"])
    assert r.status_code == 200, r.text
    first = r.json()["items"][0]
    assert (first["grams"], first["quantity"], first["unit"]) == (158.0, 1.0, "1 cup")
    assert nutrient(r.json()["totals"], "energy_kcal")["value"] == HAND["rice and lentils"][1]["energy_kcal"]
    half = {"items": [{"food_id": rice, "portion_id": cup["portion_id"], "quantity": 0.5}]}
    assert client.post("/api/v1/meals/preview", json=half, headers=user["headers"]).json()["items"][0]["grams"] == 79.0
    # FDC portions whose own amount is not 1 ("100 milliliter" of oil = 90.9 g): one portion is the labelled amount
    oil = food(client, user, CANOLA_FOUNDATION)
    ml = client.get(f"/api/v1/foods/{oil}", headers=user["headers"]).json()["portions"][0]
    assert (ml["label"], ml["gram_weight"]) == ("100 milliliter", 90.9)
    body = {"items": [{"food_id": oil, "portion_id": ml["portion_id"], "quantity": 1}]}
    assert client.post("/api/v1/meals/preview", json=body, headers=user["headers"]).json()["items"][0]["grams"] == 90.9


def test_missing_nutrient_stays_unknown_and_total_is_incomplete(client: TestClient, user: dict[str, Any]) -> None:
    canola = food(client, user, CANOLA_FOUNDATION)
    detail = client.get(f"/api/v1/foods/{canola}", headers=user["headers"]).json()
    assert detail["data_type"] == "foundation_food"
    assert "Energy" in detail["unknown"] and "Protein" in detail["unknown"]
    assert next(n for n in detail["per_100g"] if n["key"] == "energy_kcal")["value"] is None  # unknown, not 0
    assert next(n for n in detail["per_100g"] if n["key"] == "fat")["value"] == 94.5

    r = add(client, user, {"meal_time": when(), "items": items(client, user, (RICE, 150), (CANOLA_FOUNDATION, 10))})
    assert r.status_code == 201, r.text
    totals = r.json()["meal"]["totals"]
    assert totals["complete"] is False
    energy = nutrient(totals, "energy_kcal")
    assert (energy["value"], energy["complete"], energy["missing_from"]) == (195.0, False, ["Oil, canola"])
    fat = nutrient(totals, "fat")
    assert (fat["value"], fat["complete"]) == (9.9, True)  # 0.28 x 1.5 + 94.5 x 0.1 = 0.42 + 9.45
    only_oil = client.post(
        "/api/v1/meals/preview", json={"items": items(client, user, (CANOLA_FOUNDATION, 10))}, headers=user["headers"]
    )
    assert nutrient(only_oil.json()["totals"], "energy_kcal")["value"] is None  # nothing known: unknown, not 0


# ---- Food search (FR05): unknown names are never guessed ---------------------------------------------------------


def test_food_search(client: TestClient, user: dict[str, Any]) -> None:
    def search(q: str) -> dict[str, Any]:
        r = client.get("/api/v1/foods/search", params={"q": q}, headers=user["headers"])
        assert r.status_code == 200, r.text
        body: dict[str, Any] = r.json()
        return body

    arabic = search("طعمية")
    assert arabic["results"][0]["fdc_id"] == "172455" and arabic["results"][0]["matched_alias"] == "طعمية"
    assert search("فول مدمس")["results"][0]["fdc_id"] == FAVA
    assert search("Ta'meya")["results"][0]["fdc_id"] == "172455"  # punctuation and case do not matter
    eggs = search("eggs")["results"]
    assert eggs and all("egg" in h["name"].lower() for h in eggs)
    rice = search("rice")["results"]
    assert rice[0]["fdc_id"] == RICE and rice[0]["energy_kcal_per_100g"] == 130.0
    for nothing in ("qwertyuiop", "dragon fruit pie"):
        body = search(nothing)
        assert body["results"] == [] and body["message"].startswith("Not found")
    assert client.get("/api/v1/foods/search", params={"q": "rice"}).status_code == 401


def test_unknown_food_or_portion_is_refused(client: TestClient, user: dict[str, Any]) -> None:
    rice, chicken = food(client, user, RICE), food(client, user, CHICKEN)
    cup = client.get(f"/api/v1/foods/{rice}", headers=user["headers"]).json()["portions"][0]["portion_id"]
    bad = [
        ({"items": [{"food_id": "00000000-0000-4000-8000-000000000000", "grams": 10}]}, "unknown_food"),
        ({"items": [{"food_id": chicken, "portion_id": cup, "quantity": 1}]}, "unknown_portion"),
    ]
    for body, code in bad:
        r = add(client, user, body | {"meal_time": when()})
        assert (r.status_code, r.json()["code"]) == (422, code)


def test_meal_validation(client: TestClient, user: dict[str, Any]) -> None:
    rice = food(client, user, RICE)
    cases = [
        {"meal_time": when(), "items": []},
        {"meal_time": when(), "items": [{"food_id": rice}]},
        {"meal_time": when(), "items": [{"food_id": rice, "grams": 0}]},
        {"meal_time": when(), "items": [{"food_id": rice, "grams": 6000}]},
        {"meal_time": when(), "items": [{"food_id": rice, "grams": 10, "quantity": 1}]},
        {"meal_time": when()[:19], "items": [{"food_id": rice, "grams": 10}]},  # no time zone
        {"meal_time": (datetime.now(UTC) + timedelta(days=1)).isoformat(), "items": [{"food_id": rice, "grams": 10}]},
        {"meal_time": when(), "meal_type": "brunch", "items": [{"food_id": rice, "grams": 10}]},
    ]
    for body in cases:
        r = add(client, user, body)
        assert r.status_code == 422, (body, r.text)
        assert r.json()["code"] == "validation_error"
    r = client.get(
        "/api/v1/nutrition/days", params={"start": "2026-01-01", "end": "2026-12-01"}, headers=user["headers"]
    )
    assert r.status_code == 422


# ---- Saving, idempotency, edit and delete with history (FR17, NFR05, NFR06) ---------------------------------------


def twin_version(client: TestClient, user: dict[str, Any]) -> int:
    v: int = client.get("/api/v1/twin", headers=user["headers"]).json()["current_version"]
    return v


def test_confirmed_meal_makes_one_twin_version_and_retry_makes_none(client: TestClient, user: dict[str, Any]) -> None:
    before = twin_version(client, user)
    body = {"meal_time": when(), "meal_type": "breakfast", "items": items(client, user, (EGGS, 120), (BREAD, 60))}
    k = key()
    first = add(client, user, body, k)
    assert first.status_code == 201, first.text
    assert first.json()["twin_version"] == before + 1
    again = add(client, user, body, k)
    assert again.status_code == 201 and again.json() == first.json()
    assert twin_version(client, user) == before + 1
    listed = client.get("/api/v1/meals", headers=user["headers"]).json()
    assert [m["meal_id"] for m in listed] == [first.json()["meal"]["meal_id"]]
    other = add(client, user, body | {"meal_type": "lunch"}, k)
    assert (other.status_code, other.json()["code"]) == (409, "idempotency_key_reused")
    assert client.post("/api/v1/meals", json=body, headers=user["headers"]).status_code == 400  # key required


def test_edit_changes_totals_once_and_keeps_previous_version(client: TestClient, user: dict[str, Any]) -> None:
    body = {"meal_time": when(), "items": items(client, user, (CHICKEN, 120), (RICE, 150), (VEG, 150))}
    first = add(client, user, body).json()
    old_id, v1 = first["meal"]["meal_id"], first["twin_version"]
    edited = body | {"items": items(client, user, (CHICKEN, 120), (RICE, 200), (VEG, 150))}
    k = key()
    r = client.put(f"/api/v1/meals/{old_id}", json=edited, headers=user["headers"] | k)
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["twin_version"] == v1 + 1
    assert new["meal"]["meal_id"] != old_id
    assert nutrient(new["meal"]["totals"], "energy_kcal")["value"] == 555.5  # 490.5 + 130 x 0.5
    retry = client.put(f"/api/v1/meals/{old_id}", json=edited, headers=user["headers"] | k)
    assert retry.json() == new and twin_version(client, user) == v1 + 1  # retried save: no duplicate
    again = client.put(f"/api/v1/meals/{old_id}", json=edited, headers=user["headers"] | key())
    assert (again.status_code, again.json()["code"]) == (409, "already_replaced")

    old = client.get(f"/api/v1/meals/{old_id}", headers=user["headers"]).json()
    assert old["status"] == "replaced" and old["replaced_by"] == new["meal"]["meal_id"]
    assert nutrient(old["totals"], "energy_kcal")["value"] == 490.5  # the previous version is kept as it was
    detail = client.get(f"/api/v1/meals/{new['meal']['meal_id']}", headers=user["headers"]).json()
    assert [h["status"] for h in detail["history"]] == ["current", "replaced"]
    assert [h["energy_kcal"] for h in detail["history"]] == [555.5, 490.5]
    listed = client.get("/api/v1/meals", headers=user["headers"]).json()
    assert [m["meal_id"] for m in listed] == [new["meal"]["meal_id"]]
    day = client.get("/api/v1/nutrition/days", headers=user["headers"]).json()
    assert nutrient(day["totals"], "energy_kcal")["value"] == 555.5  # counted once


def test_delete_keeps_the_record(client: TestClient, user: dict[str, Any]) -> None:
    meal = add(client, user, {"meal_time": when(), "items": items(client, user, (RICE, 100))}).json()
    meal_id, v = meal["meal"]["meal_id"], meal["twin_version"]
    r = client.delete(f"/api/v1/meals/{meal_id}", headers=user["headers"])
    assert r.status_code == 200 and r.json()["twin_version"] == v + 1
    assert client.delete(f"/api/v1/meals/{meal_id}", headers=user["headers"]).json()["twin_version"] is None
    assert client.get("/api/v1/meals", headers=user["headers"]).json() == []
    kept = client.get(f"/api/v1/meals/{meal_id}", headers=user["headers"]).json()
    assert kept["status"] == "deleted" and nutrient(kept["totals"], "energy_kcal")["value"] == 130.0
    put = client.put(f"/api/v1/meals/{meal_id}", json={"meal_time": when(), "items": items(client, user, (RICE, 50))},
                     headers=user["headers"] | key())  # fmt: skip
    assert (put.status_code, put.json()["code"]) == (409, "meal_deleted")


def test_another_users_meals_are_not_visible(client: TestClient, user: dict[str, Any]) -> None:
    meal_id = add(client, user, {"meal_time": when(), "items": items(client, user, (RICE, 100))}).json()["meal"][
        "meal_id"
    ]
    other = register(client, "Other")
    assert client.get(f"/api/v1/meals/{meal_id}", headers=other["headers"]).status_code == 404
    put = client.put(f"/api/v1/meals/{meal_id}", json={"meal_time": when(), "items": items(client, user, (RICE, 1))},
                     headers=other["headers"] | key())  # fmt: skip
    assert put.status_code == 404
    assert client.delete(f"/api/v1/meals/{meal_id}", headers=other["headers"]).status_code == 404
    assert client.get("/api/v1/meals", headers=other["headers"]).json() == []
    assert client.get("/api/v1/nutrition/days", headers=other["headers"]).json()["days"] == []


# ---- Totals per day and period (FR11) ----------------------------------------------------------------------------


def test_day_and_period_totals(client: TestClient, user: dict[str, Any]) -> None:
    add(client, user, {"meal_time": when(1), "items": items(client, user, (EGGS, 120))})  # yesterday: 149 x 1.2
    add(client, user, {"meal_time": when(0, 2), "items": items(client, user, (BREAD, 60))})  # today: 252 x 0.6
    add(client, user, {"meal_time": when(0, 1), "items": items(client, user, (RICE, 100), (CANOLA_FOUNDATION, 5))})
    r = client.get("/api/v1/nutrition/days", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    today, yesterday = body["days"]
    assert (today["meals"], yesterday["meals"]) == (2, 1)
    assert nutrient(yesterday["totals"], "energy_kcal") | {"missing_from": None} == {
        "key": "energy_kcal", "label": "Energy", "unit": "kcal", "value": 178.8, "complete": True, "missing_from": None,
    }  # fmt: skip
    t = nutrient(today["totals"], "energy_kcal")
    assert (t["value"], t["complete"], t["missing_from"]) == (281.2, False, ["Oil, canola"])
    p = nutrient(body["totals"], "energy_kcal")
    assert (p["value"], p["complete"]) == (460.0, False)
    t = when(0, 1, -5)
    other_zone = add(client, user, {"meal_time": t, "items": items(client, user, (RICE, 100))}).json()
    assert other_zone["meal"]["local_date"] == t[:10]  # the day as the phone saw it (UTC-5), not the server's


# ---- The twin keeps recent intake (task 7) -------------------------------------------------------------------------


def test_twin_holds_recent_intake(client: TestClient, user: dict[str, Any]) -> None:
    r = add(client, user, {"meal_time": when(), "items": items(client, user, (CHICKEN, 120), (LETTUCE, 80))})
    version = r.json()["twin_version"]
    state = client.get(f"/api/v1/twin/versions/{version}", headers=user["headers"]).json()
    day = state["snapshot"]["intake"]["days"][when()[:10]]
    assert day == {
        "meals": 1, "complete": True,
        "nutrients": day["nutrients"] | {"energy_kcal": "210.0", "protein": "38.3"},
    }  # fmt: skip
    assert {c["section"] for c in state["changes"]} == {"intake"}  # no "unknown -> unknown" noise from other sections
    change = next(c for c in state["changes"] if c["section"] == "intake")
    assert change["change"] == "added" and change["after"]["energy_kcal"] == "210.0"
    assert {"record_type": "meal", "record_id": r.json()["meal"]["meal_id"]} in [
        {"record_type": s["record_type"], "record_id": s["record_id"]} for s in state["sources"]
    ]


# ---- Meal catalogue v0 -------------------------------------------------------------------------------------------


def test_catalogue_loads_cleanly(client: TestClient, user: dict[str, Any]) -> None:
    report = REPORT["catalogue"]
    assert report.rejected == [] and report.aliases_rejected == []
    assert len(report.loaded) >= 30
    meals = client.get("/api/v1/catalogue", headers=user["headers"]).json()
    assert len(meals) >= 30
    assert len({m["cuisine"] for m in meals}) >= 15  # food from many places, no single kitchen dominates
    assert max(Counter(m["cuisine"] for m in meals).values()) <= len(meals) / 3
    a = next(m for m in meals if m["slug"] == "legacy-a-chicken-salad-peanut")
    assert a["fixture"] is True
    assert "peanut" in a["items"][2]["contains"]
    assert nutrient(a["totals"], "energy_kcal")["value"] == HAND["legacy meal A"][1]["energy_kcal"]
    assert all(i["kg_id"] for m in meals for i in m["items"])  # every ingredient resolved in the KG


def test_catalogue_rejects_unresolved_ingredients_and_says_why(client: TestClient, tmp_path: Path) -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.catalogue.loader import Report, load_meals
    from app.core.config import get_settings
    from app.kg.bridge import get_kg

    bad = tmp_path / "meals.yaml"
    bad.write_text(
        """
version: 1
defaults: {curator: test, source: test, reviewed: false}
meals:
  - id: test-unresolved
    name: Test meal with unresolved ingredients
    cuisine: Test
    meal_types: [lunch]
    cost_level: low
    ingredients:
      - {name: Dragon fruit pie, fdc_id: 999999999, grams: 100, kg: dragon fruit pie}
      - {name: Onion, fdc_id: 170000, grams: 20, kg: onion}
      - {name: Rice, fdc_id: 169757, grams: 100, kg: white rice}
  - id: test-bad-type
    name: Bad meal type
    cuisine: Test
    meal_types: [brunch]
    cost_level: low
    ingredients:
      - {name: Rice, fdc_id: 169757, grams: 100, kg: white rice}
""",
        encoding="utf-8",
    )

    async def run() -> Report:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with async_sessionmaker(engine)() as db:
                report = Report()
                await load_meals(db, get_kg(), report, bad)
                await db.rollback()
                return report
        finally:
            await engine.dispose()

    report = asyncio.run(run())
    assert report.loaded == []
    reasons = {p.meal: p.reasons for p in report.rejected}
    assert set(reasons) == {"test-unresolved", "test-bad-type"}
    unresolved = reasons["test-unresolved"]
    assert any("FDC id 999999999 is not in the loaded FoodData Central data" in r for r in unresolved)
    assert any("'dragon fruit pie' does not resolve" in r for r in unresolved)
    assert any("'onion' is ambiguous" in r and "FOODON_" in r for r in unresolved)
    assert any("meal_types" in r for r in reasons["test-bad-type"])


def test_the_same_meal_at_the_same_time_is_saved_twice_only_after_the_user_confirms(
    client: TestClient, user: dict[str, Any]
) -> None:
    body = {"items": items(client, user, (RICE, 150), (LENTILS, 100)), "meal_time": when(minutes_ago=200)}
    assert add(client, user, body).status_code == 201
    version = twin_version(client, user)
    again = body | {"items": items(client, user, (LENTILS, 120), (RICE, 150)), "meal_time": when(minutes_ago=190)}
    k = key()
    r = add(client, user, again, k)
    assert (r.status_code, r.json()["code"]) == (409, "duplicate_meal")
    assert twin_version(client, user) == version
    assert add(client, user, again | {"confirm_new": True}, k).status_code == 201  # the same form, now answered
    assert add(client, user, body | {"items": items(client, user, (RICE, 150))}).status_code == 201  # other foods
    assert add(client, user, body | {"meal_time": when(minutes_ago=300)}).status_code == 201  # another time


def test_a_meal_dropped_from_the_file_is_retired_not_deleted(client: TestClient, tmp_path: Path) -> None:
    """Old suggestions keep pointing to it; it is no longer listed or suggested, and the file can bring it back."""
    import asyncio
    from types import SimpleNamespace

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.catalogue.files import MEALS_FILE
    from app.catalogue.loader import load_all
    from app.core.config import get_settings
    from app.db.models import CatalogueMeal
    from app.kg.bridge import get_kg
    from app.recommend.roles import CataloguePlanner

    async def run() -> SimpleNamespace:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with async_sessionmaker(engine)() as db:
                text = MEALS_FILE.read_text(encoding="utf-8")
                start = text.index("  - id: dal-rice\n")
                shorter = tmp_path / "meals.yaml"
                shorter.write_text(text[:start] + text[text.index("  - id: ", start + 5) :], encoding="utf-8")
                report = await load_all(db, get_kg(), shorter)
                meal = await db.scalar(select(CatalogueMeal).where(CatalogueMeal.slug == "dal-rice"))
                offered = {c.slug for c in await CataloguePlanner().candidates(db)}
                await load_all(db, get_kg())
                back = {c.slug for c in await CataloguePlanner().candidates(db)}
                return SimpleNamespace(report=report, meal=meal, offered=offered, back=back)  # nothing is committed
        finally:
            await engine.dispose()

    got = asyncio.run(run())
    assert got.report.not_in_file == ["dal-rice"] and "Retired" in got.report.text()
    assert got.meal is not None
    assert "dal-rice" not in got.offered and "dal-rice" in got.back
