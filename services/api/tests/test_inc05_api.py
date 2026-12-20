"""INC-05 acceptance tests through the API, the database and the real catalogue and knowledge graph."""

import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import key, services_up
from tests.test_inc04_api import another, ask, client, jobs, now, person, read, rows, save  # noqa: F401

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

URL = "/api/v1/daily-records"
CAIRO = timezone(timedelta(hours=2))


def day(back: int = 0) -> datetime:
    """Noon UTC some days ago. For today it is midnight: noon is still to come when the tests run in the morning."""
    hour = 12 if back else 0
    return (datetime.now(UTC) - timedelta(days=back)).replace(hour=hour, minute=0, second=0, microsecond=0)


def post(client: TestClient, h: dict[str, str], *records: dict[str, Any], status: int = 201) -> dict[str, Any]:  # noqa: F811
    r = client.post(URL, json={"records": list(records)}, headers=h | key())
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    return body


def version(client: TestClient, h: dict[str, str]) -> int:  # noqa: F811
    return int(client.get("/api/v1/twin", headers=h).json()["current_version"])


def progress(client: TestClient, h: dict[str, str], back: int = 6) -> dict[str, Any]:  # noqa: F811
    end = datetime.now(UTC).date()
    r = client.get(
        "/api/v1/progress", params={"start": str(end - timedelta(days=back)), "end": str(end)}, headers=h
    )  # fmt: skip
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def night(back: int = 1) -> dict[str, Any]:
    """23:00 to 07:00 in Cairo, waking up `back` days ago."""
    wake = (datetime.now(CAIRO) - timedelta(days=back)).replace(hour=7, minute=0, second=0, microsecond=0)
    return {"record_type": "sleep", "start": (wake - timedelta(hours=8)).isoformat(), "end": wake.isoformat()}


def test_overnight_sleep_is_stored_once_on_the_wake_up_day_and_stress_stays_unknown(client: TestClient) -> None:  # noqa: F811
    h, body = person(client), night()
    k = key()
    first = client.post(URL, json={"records": [body]}, headers=h | k)
    again = client.post(URL, json={"records": [body]}, headers=h | k)  # a retry
    assert first.status_code == 201 and first.json() == again.json()
    rec = first.json()["records"][0]
    wake_day = body["end"][:10]
    assert rec["value"] == 480 and rec["unit"] == "min" and rec["local_date"] == wake_day
    second = client.post(URL, json={"records": [body]}, headers=h | key())  # the same night entered again
    assert second.status_code == 409 and second.json()["code"] == "overlapping_record"

    days = {d["date"]: d for d in progress(client, h)["days"]}
    assert days[wake_day]["sleep_min"] == 480 and days[wake_day]["stress"] is None
    before = str(datetime.fromisoformat(wake_day).date() - timedelta(days=1))
    assert days[before]["sleep_min"] is None
    twin = client.get("/api/v1/twin", headers=h).json()["snapshot"]["lifestyle"]["days"]
    assert twin == {wake_day: {"sleep_min": "480"}}  # no stress key: unknown, not zero


def test_a_duration_and_an_interval_of_one_day_are_never_added_up(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    body = night()
    post(client, h, {"record_type": "sleep", "minutes": 360, "at": body["end"]})
    assert post(client, h, body, status=409)["code"] == "overlapping_record"


def test_estimated_energy_is_separate_labelled_and_recalculated(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    walk = {"record_type": "exercise", "exercise": "walking", "minutes": 30, "at": day(1).isoformat()}
    rec = post(client, h, walk)["records"][0]
    assert rec["value"] == 30 and rec["unit"] == "min"
    assert rec["estimate"]["kcal"] == 118 and "Estimate, not measured" in rec["estimate"]["method"]
    assert rec["estimate"]["source"]["url"].startswith("https://pacompendium.com/")
    stored = rows(
        "SELECT value, is_estimated, estimation_method, source FROM daily_record WHERE parent_id = :p",
        p=uuid.UUID(rec["record_id"]),
    )
    assert len(stored) == 1 and stored[0][1] is True and stored[0][2] and stored[0][3] == "calculation"
    observed = rows("SELECT is_estimated FROM daily_record WHERE record_id = :r", r=uuid.UUID(rec["record_id"]))
    assert observed[0][0] is False
    assert [r["record_type"] for r in client.get(URL, headers=h).json()].count("energy_expenditure") == 0

    fixed = client.put(f"{URL}/{rec['record_id']}", json=walk | {"minutes": 60}, headers=h | key()).json()
    d = next(d for d in progress(client, h)["days"] if d["date"] == str(day(1).date()))
    assert (d["exercise_min"], d["exercise_kcal_estimated"], d["exercise_kcal_complete"]) == (60, 236, True)
    history = client.get(f"{URL}/{fixed['records'][0]['record_id']}", headers=h).json()["history"]
    assert [(r["value"], r["status"]) for r in history] == [(60, "current"), (30, "replaced")]


def test_exercise_without_a_published_value_has_no_number(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    body = {"record_type": "exercise", "exercise": "other", "name": "Padel", "minutes": 40, "at": day(1).isoformat()}
    est = post(client, h, body)["records"][0]["estimate"]
    assert est["kcal"] is None and est["source"] is None and "no published value" in est["method"]
    d = next(d for d in progress(client, h)["days"] if d["exercise_min"])
    assert d["exercise_kcal_estimated"] is None and d["exercise_kcal_complete"] is False


def test_one_event_counts_once(client: TestClient) -> None:  # noqa: F811
    h, at = person(client), day(1)
    walk = {"record_type": "exercise", "exercise": "walking", "minutes": 30, "at": at.isoformat()}
    post(client, h, walk)
    late = walk | {"at": (at + timedelta(minutes=20)).isoformat(), "exercise": "running"}
    assert post(client, h, late, status=409)["code"] == "overlapping_record"
    v = version(client, h)
    steps = {"record_type": "steps", "steps": 4000, "at": at.isoformat()}
    assert post(client, h, steps)["twin_version"] == v + 1
    assert post(client, h, steps)["twin_version"] is None  # the same total again
    post(client, h, steps | {"steps": 9000})  # the day's total so far, not another 9000
    assert next(d for d in progress(client, h)["days"] if d["steps"])["steps"] == 9000


def test_many_records_make_one_version_and_the_history_names_them(client: TestClient) -> None:  # noqa: F811
    h, at = person(client), day(1).isoformat()
    v = version(client, h)
    saved = post(
        client, h, {"record_type": "activity", "level": "active", "at": at},
        {"record_type": "stress", "score": 0, "at": at}, {"record_type": "symptom", "name": "Headache", "at": at},
        {"record_type": "routine", "name": "Night shift", "at": at},
        {"record_type": "weight", "weight_kg": 61.5, "at": at},
    )  # fmt: skip
    assert saved["twin_version"] == v + 1
    latest = client.get("/api/v1/twin/versions", headers=h).json()[0]
    change = next(c for c in latest["changes"] if c["section"] == "lifestyle")["after"]
    assert change["stress"] == "0"  # an entered zero is a value
    assert change["symptoms"] == [{"name": "Headache", "severity": None}] and change["routines"] == ["Night shift"]
    assert len(latest["sources"]) == 5


def test_delete_keeps_the_record_and_stops_counting_it(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    rec = post(client, h, {"record_type": "weight", "weight_kg": 90, "at": now()})["records"][0]
    assert client.get("/api/v1/profile", headers=h).json()["weight"]["value_kg"] == 90
    gone = client.delete(f"{URL}/{rec['record_id']}", headers=h).json()
    assert gone["twin_version"] and client.delete(f"{URL}/{rec['record_id']}", headers=h).json()["twin_version"] is None
    assert client.get("/api/v1/profile", headers=h).json()["weight"]["value_kg"] == 62
    assert client.get(f"{URL}/{rec['record_id']}", headers=h).json()["status"] == "deleted"


def test_records_are_private_and_validated(client: TestClient) -> None:  # noqa: F811
    h, other = person(client), person(client)
    rec = post(client, h, {"record_type": "stress", "score": 3, "at": now()})["records"][0]
    assert client.get(f"{URL}/{rec['record_id']}", headers=other).status_code == 404
    assert client.delete(f"{URL}/{rec['record_id']}", headers=other).status_code == 404
    assert client.get(URL).status_code == 401 and client.get("/api/v1/progress").status_code == 401
    future = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    for bad in (
        {"record_type": "stress", "score": 11, "at": now()}, {"record_type": "stress", "score": 3, "at": future},
        {"record_type": "sleep", "at": now()},
        {"record_type": "exercise", "exercise": "flying", "minutes": 5, "at": now()},
        {"record_type": "energy_expenditure", "value": 900, "at": now()},
    ):  # fmt: skip
        post(client, h, bad, status=422)


# ---- feedback ------------------------------------------------------------------------------------------------------


def answer(client: TestClient, h: dict[str, str], rid: str, status: int = 201, **body: Any) -> dict[str, Any]:  # noqa: F811
    r = client.post(
        f"/api/v1/recommendations/{rid}/feedback", json={"answer": "followed", "at": now()} | body, headers=h | key()
    )
    assert r.status_code == status, r.text
    out: dict[str, Any] = r.json()
    return out


def test_feedback_changes_the_next_request_and_not_the_old_suggestion(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    old = ask(client, h)
    v, food = version(client, h), old["meal"]["items"][0]["name"]
    said = answer(client, h, old["recommendation_id"], answer="declined", reasons=["dont_like"], dislikes=[food])
    assert said["twin_version"] == v + 1 and said["dislikes_added"] == [food]
    stored = rows(
        "SELECT recommendation_id, adherence_status, reason FROM feedback WHERE feedback_id = :f",
        f=uuid.UUID(said["feedback"]["feedback_id"]),
    )
    assert (str(stored[0][0]), stored[0][1], stored[0][2]) == (old["recommendation_id"], "declined", "dont_like")

    after = read(client, h, old["recommendation_id"])
    assert after["feedback"]["answer"] == "declined"
    assert {k: x for k, x in after.items() if k != "feedback"} == {k: x for k, x in old.items() if k != "feedback"}

    new = ask(client, h)
    assert new["meal"]["name"] != old["meal"]["name"]
    out = next(c for c in new["considered"] if c["meal"] == old["meal"]["name"])
    assert out["outcome"] == "RANKED_OUT" and food in out["reason"]


def test_ate_it_logs_the_meal_once_and_the_suggestion_stays(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    rec = ask(client, h)
    first = answer(client, h, rec["recommendation_id"], add_to_log=True)
    assert first["feedback"]["meal_id"]
    changed = answer(client, h, rec["recommendation_id"], add_to_log=True, rating=5, comment="nice")
    assert changed["feedback"]["meal_id"] == first["feedback"]["meal_id"]
    meals = client.get("/api/v1/meals", headers=h).json()
    assert len(meals) == 1 and meals[0]["source"] == "recommendation"
    assert [i["grams"] for i in meals[0]["items"]] == [i["grams"] for i in rec["meal"]["items"]]
    assert read(client, h, rec["recommendation_id"])["status"] == "RELEASED"
    p = progress(client, h)
    assert p["adherence"] == {"followed": 1, "partly": 0, "declined": 0, "unanswered": 0}
    kept = rows(
        "SELECT count(*) FROM feedback WHERE recommendation_id = :r", r=uuid.UUID(rec["recommendation_id"])
    )  # fmt: skip
    assert kept[0][0] == 2  # the first answer is history
    snapshot = client.get("/api/v1/twin", headers=h).json()["snapshot"]
    assert "nice" not in str(snapshot) and snapshot["feedback"][0]["rating"] == 5
    assert (
        answer(client, h, rec["recommendation_id"], add_to_log=True, rating=5, comment="nice")["twin_version"] is None
    )


def test_a_new_allergy_still_outdates_an_answered_suggestion(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    rec = ask(client, h)
    answer(client, h, rec["recommendation_id"])
    save(client, h, {"allergies": {"declared": "listed", "items": ["sesame"]}})
    assert read(client, h, rec["recommendation_id"])["status"] == "OUTDATED"


def test_feedback_is_owned_and_checked(client: TestClient) -> None:  # noqa: F811
    h, other = person(client), person(client)
    rid = ask(client, h)["recommendation_id"]
    answer(client, other, rid, status=404)
    answer(client, h, rid, status=422, dislikes=["pizza"])
    answer(client, h, rid, status=422, rating=6)
    answer(client, h, rid, status=422, answer="declined", add_to_log=True)
    missing = person(client, date_of_birth=None)
    stopped = ask(client, missing)
    assert stopped["meal"] is None
    answer(client, missing, stopped["recommendation_id"], status=409)


def test_unanswered_is_unknown_never_followed(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    ask(client, h)
    assert progress(client, h)["adherence"] == {"followed": 0, "partly": 0, "declined": 0, "unanswered": 1}


def test_a_request_shows_lifestyle_records_used_and_missing(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    bare = ask(client, h)
    assert bare["lifestyle"]["used"] == [] and "sleep" in bare["lifestyle"]["unavailable"]
    wide = next(r for r in bare["references"] if r["kind"] == "EER")
    post(client, h, {"record_type": "activity", "level": "active", "at": now()}, night(0) if _awake() else night(1))
    rec = ask(client, h)
    assert [u["kind"] for u in rec["lifestyle"]["used"]] == ["activity level"]
    assert [u["kind"] for u in rec["lifestyle"]["recorded_not_used"]] == ["sleep"]
    assert rec["lifestyle"]["recorded_not_used"][0]["text"] == "8 h"
    assert "steps" in rec["lifestyle"]["unavailable"]
    exact = next(r for r in rec["references"] if r["kind"] == "EER")
    assert exact["lower"] == exact["upper"] and wide["lower"] < exact["lower"] < wide["upper"]


def _awake() -> bool:
    return datetime.now(CAIRO).hour >= 8


# ---- progress and quick add ----------------------------------------------------------------------------------------


def test_every_target_has_a_source_and_none_is_invented(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    r = client.post(
        "/api/v1/profile/goals", headers=h | key(),
        json={"goal_type": "weight_loss", "target_value": 58, "target_unit": "kg"},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    p = progress(client, h)
    assert {t["key"] for t in p["targets"]} == {"sodium", "fibre", "protein", "energy_kcal", "weight_kg"}
    for t in p["targets"]:
        assert t["source"]["name"] and (t["source"]["url"] or t["source"]["name"].startswith("Your goal"))
    assert p["averages"] == [] and p["nutrition_total"] is None  # nothing logged: nothing is shown as zero
    assert all(d["nutrition"] is None and d["steps"] is None for d in p["days"]) and len(p["days"]) == 7

    nobody = person(client, date_of_birth=None, weight_kg=None, height_cm=None)
    q = progress(client, nobody)
    assert q["targets"] == [] and "date of birth" in q["targets_missing"]


def test_quick_add_proposes_and_the_same_service_saves(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    v = version(client, h)
    r = client.post(
        "/api/v1/assistant/quick-add", json={"text": "my weight is 69 and I slept 6 hours", "local_time": now()},
        headers=h,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert [x["record_type"] for x in r.json()["records"]] == ["weight", "sleep"]
    assert version(client, h) == v  # nothing saved yet
    assert post(client, h, *r.json()["records"])["twin_version"] == v + 1
    assert client.get("/api/v1/profile", headers=h).json()["weight"]["value_kg"] == 69
    arabic = client.post(
        "/api/v1/assistant/quick-add", json={"text": "مبسوط", "local_time": now()}, headers=h
    ).json()  # fmt: skip
    assert arabic["language"] == "ar" and arabic["records"] == [] and "مفهمتش" in arabic["message"]
    assert client.post("/api/v1/assistant/quick-add", json={"text": "x", "local_time": now()}).status_code == 401


def test_an_older_snapshot_layout_is_not_a_change(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    v = version(client, h)
    rows(
        "UPDATE twin_state SET snapshot = (snapshot - 'lifestyle' - 'feedback') || '{\"schema\": 2}' "
        "WHERE twin_id = (SELECT twin_id FROM digital_twin WHERE user_id = :u)",
        u=uuid.UUID(client.get("/api/v1/auth/me", headers=h).json()["user_id"]),
    )
    save(client, h, {"allergies": {"declared": "none"}})
    assert version(client, h) == v


def test_a_time_with_an_offset_is_not_a_second_change(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    cairo_now = datetime.now(CAIRO).isoformat()
    answer(client, h, ask(client, h)["recommendation_id"], at=cairo_now)
    post(client, h, {"record_type": "weight", "weight_kg": 61, "at": cairo_now})
    post(client, h, {"record_type": "stress", "score": 4, "at": cairo_now})
    stress, weight = client.get("/api/v1/twin/versions", headers=h).json()[:2]
    assert {c["section"] for c in stress["changes"]} == {"lifestyle"}
    assert "feedback" not in {c["section"] for c in weight["changes"]}


def test_a_distance_without_a_time_is_saved_with_the_time_unknown(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    r = client.post("/api/v1/assistant/quick-add", json={"text": "walked 5 km", "local_time": now()}, headers=h).json()
    assert r["read_by"] == "rules"
    rec = post(client, h, *r["records"])["records"][0]
    assert rec["value"] is None and rec["distance_km"] == 5 and rec["estimate"]["kcal"] is None
    d = next(d for d in progress(client, h)["days"] if d["exercise_km"])
    assert d["exercise_min"] is None and d["exercise_min_complete"] is False and d["exercise_km"] == 5
    timed = client.put(f"{URL}/{rec['record_id']}", json=r["records"][0] | {"minutes": 60}, headers=h | key()).json()
    assert timed["records"][0]["estimate"]["kcal"] and timed["records"][0]["distance_km"] == 5


# ---- import from the phone's health app (FR38) -----------------------------------------------------------------------


def phone(client: TestClient, h: dict[str, str], *samples: tuple[str, dict[str, Any]]) -> dict[str, Any]:  # noqa: F811
    body = {
        "platform": "health_connect",
        "samples": [{"external_id": i, "origin": "Samsung Health", "record": r} for i, r in samples],
    }
    r = client.post("/api/v1/health-import", json=body, headers=h | key())
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def counts(out: dict[str, Any]) -> tuple[int, int, int, int]:
    return out["added"], out["updated"], out["unchanged"], out["kept_yours"]


def steps_of(n: int, back: int = 1) -> tuple[str, dict[str, Any]]:
    return f"steps:{back}", {"record_type": "steps", "steps": n, "at": day(back).isoformat()}


def test_the_same_phone_event_counts_once_and_keeps_where_it_came_from(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    walk = {"record_type": "exercise", "exercise": "walking", "minutes": 30, "at": day(1).isoformat()}
    samples = (("s1", night()), ("w1", walk), steps_of(7000))
    v = version(client, h)
    first = phone(client, h, *samples)
    assert counts(first) == (3, 0, 0, 0) and first["twin_version"] == v + 1
    again = phone(client, h, *samples)
    assert counts(again) == (0, 0, 3, 0) and again["twin_version"] is None
    records = {r["record_type"]: r for r in client.get(URL, headers=h).json()}
    assert records["sleep"]["basis"] == "From Health Connect (Samsung Health)" and records["sleep"]["value"] == 480
    assert records["exercise"]["estimate"]["kcal"] == 118
    d = next(d for d in progress(client, h)["days"] if d["steps"])
    assert d["steps"] == 7000


def test_a_changed_phone_value_is_a_correction_with_history(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    phone(client, h, steps_of(4000, 0))
    assert counts(phone(client, h, steps_of(6500, 0))) == (0, 1, 0, 0)
    rec = next(r for r in client.get(URL, headers=h).json() if r["record_type"] == "steps")
    history = client.get(f"{URL}/{rec['record_id']}", headers=h).json()["history"]
    assert [(r["value"], r["status"]) for r in history] == [(6500, "current"), (4000, "replaced")]


def test_what_the_user_typed_corrected_or_deleted_wins_over_the_phone(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    post(client, h, steps_of(9000)[1])
    body = night()
    post(client, h, {"record_type": "sleep", "minutes": 400, "at": body["end"]})
    typed = {"record_type": "exercise", "exercise": "walking", "minutes": 30, "time_known": False}
    post(client, h, typed | {"at": day(1).isoformat()})
    walk = {"record_type": "exercise", "exercise": "walking", "minutes": 28, "at": day(1).isoformat()}
    assert counts(phone(client, h, steps_of(7000), ("s", body), ("w", walk))) == (0, 0, 0, 3)

    weight = ("kg", {"record_type": "weight", "weight_kg": 80, "at": now()})
    phone(client, h, weight, steps_of(3000, 3))
    rec = {r["record_type"]: r for r in client.get(URL, headers=h).json() if r["basis"].startswith("From")}
    client.delete(f"{URL}/{rec['weight']['record_id']}", headers=h)
    fixed = client.put(f"{URL}/{rec['steps']['record_id']}", json=steps_of(3300, 3)[1], headers=h | key())
    assert fixed.json()["records"][0]["basis"] == "Entered by you"
    assert counts(phone(client, h, weight, steps_of(3100, 3))) == (0, 0, 0, 2)


def test_an_import_takes_only_the_four_kinds_and_needs_an_account(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    bad = {"external_id": "x", "record": {"record_type": "stress", "score": 3, "at": now()}}
    body = {"platform": "health_connect", "samples": [bad]}
    assert client.post("/api/v1/health-import", json=body, headers=h | key()).status_code == 422
    assert client.post("/api/v1/health-import", json=body | {"samples": []}, headers=key()).status_code == 401
    a, b = person(client), person(client)
    assert counts(phone(client, a, steps_of(100)))[0] == counts(phone(client, b, steps_of(100)))[0] == 1


def test_a_meal_already_logged_by_hand_is_not_added_again_from_a_suggestion(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    rec = ask(client, h)
    meal = [{"food_id": i["food_id"], "grams": i["grams"]} for i in rec["meal"]["items"]]
    r = client.post("/api/v1/meals", json={"items": meal, "meal_time": now()}, headers=h | key())
    assert r.status_code == 201, r.text
    assert answer(client, h, rec["recommendation_id"], 409, add_to_log=True)["code"] == "duplicate_meal"
    assert answer(client, h, rec["recommendation_id"])["feedback"]["meal_id"] is None
    assert len(client.get("/api/v1/meals", headers=h).json()) == 1


def test_a_liked_food_that_is_an_allergen_is_shown_with_the_allergy(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    body = {
        "allergies": {"declared": "listed", "items": ["peanut", "crustacean shellfish", "kiwi"]},
        "preferences": {"like": ["Peanut butter", "shrimp", "kiwi", "lentils"]},
    }
    r = client.put("/api/v1/profile", json=body, headers=h | key())
    assert r.status_code == 200, r.text
    found = {(c["food"], c["allergen"]) for c in client.get("/api/v1/profile", headers=h).json()["conflicts"]}
    assert found == {("Peanut butter", "peanut"), ("shrimp", "crustacean shellfish"), ("kiwi", "kiwi")}


def test_a_blood_sugar_goal_is_said_to_be_unused(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    assert client.post("/api/v1/profile/goals", json={"goal_type": "glucose_control"}, headers=h | key()).is_success
    assert any("blood sugar was not used" in x["text"] for x in ask(client, h)["limitations"])
