"""INC-07 part A acceptance tests: sharing, access control, review and the portal's sign-in (FR36, FR37, NFR07, NFR09).

Everything runs through the API with the real database, knowledge graph and catalogue; only the queue is in-process.
"""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import PASSWORD, clear_rate_limits, key, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

from tests.test_inc04_api import ask, client, jobs, person, read, rows, save  # noqa: E402, F401

D = "/api/v1/dietitian"
ALL = ["profile", "meals", "daily_records", "medications", "recommendations"]
HIDDEN = "not shared with you"


def dietitian(client: TestClient, name: str = "Dr. Test") -> dict[str, Any]:  # noqa: F811
    clear_rate_limits()
    email = f"diet-{uuid.uuid4().hex[:12]}@example.com"
    body = {"name": name, "email": email, "password": PASSWORD, "license_number": "TEST-001"}
    r = client.post(f"{D}/register", json=body)
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    code = client.get(f"{D}/share-code", headers=headers).json()["share_code"]
    client.cookies.clear()
    return {"headers": headers, "code": code, "email": email}


def share(client: TestClient, user: dict[str, str], d: dict[str, Any], scopes: list[str]) -> dict[str, Any]:  # noqa: F811
    clear_rate_limits()
    r = client.post("/api/v1/sharing", json={"share_code": d["code"], "scopes": scopes}, headers=user | key())
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def my_id(client: TestClient, headers: dict[str, str]) -> str:  # noqa: F811
    return str(client.get("/api/v1/auth/me", headers=headers).json()["user_id"])


def records(client: TestClient, d: dict[str, Any], user_id: str, scope: str) -> Any:  # noqa: F811
    return client.get(f"{D}/patients/{user_id}/records", params={"scope": scope}, headers=d["headers"])


def send(client: TestClient, d: dict[str, Any], rid: str, decision: str, items: Any = None) -> Any:  # noqa: F811
    body = {"decision": decision, "reason": "Because of the portion size."}
    if items is not None:
        body["revised_items"] = items
    return client.post(f"/api/v1/recommendations/{rid}/review", json=body, headers=d["headers"] | key())


def food(client: TestClient, d: dict[str, Any], name: str) -> str:  # noqa: F811
    hits = client.get(f"{D}/foods", params={"q": name}, headers=d["headers"]).json()
    assert hits, f"no checkable food for {name}"
    return str(hits[0]["food_id"])


def released(client: TestClient, user: dict[str, str]) -> dict[str, Any]:  # noqa: F811
    rec = ask(client, user)
    assert rec["status"] == "RELEASED", rec["message"]
    return rec


# ---- Accounts ------------------------------------------------------------------------------------------------------


def test_the_two_kinds_of_account_are_kept_apart(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    for path in ("/api/v1/profile", "/api/v1/twin", "/api/v1/meals", "/api/v1/recommendations", "/api/v1/sharing"):
        assert client.get(path, headers=d["headers"]).status_code == 403, path
    for path in ("/patients", "/share-code", "/reviews/queue", "/foods"):
        assert client.get(D + path, headers=user).status_code == 403, path
        assert client.get(D + path).status_code == 401, path
    r = client.post("/api/v1/auth/login", json={"email": d["email"], "password": PASSWORD})
    assert (r.status_code, r.json()["code"]) == (403, "wrong_account")
    r = client.post("/api/v1/auth/login", json={"email": d["email"], "password": "not the password"})
    assert r.status_code == 401  # the kind of account is named only after a right password


def test_portal_session_uses_a_cookie_scripts_cannot_read(client: TestClient) -> None:  # noqa: F811
    d = dietitian(client)
    r = client.post(f"{D}/login", json={"email": d["email"], "password": PASSWORD})
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=strict" in cookie.lower() and f"Path={D}" in cookie
    assert "refresh_token" not in r.json()
    again = client.post(f"{D}/refresh")
    assert again.status_code == 200
    headers = {"Authorization": f"Bearer {again.json()['access_token']}"}
    assert client.get(f"{D}/patients", headers=headers).json() == []
    assert client.post(f"{D}/logout", headers=headers).status_code == 204
    assert client.get(f"{D}/patients", headers=headers).status_code == 401
    client.cookies.clear()
    assert client.post(f"{D}/refresh").status_code == 401


def test_share_code_shows_who_it_is_and_can_be_changed(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client, "Dr. Salma"), person(client)
    typed = d["code"].replace("-", " ").lower()
    r = client.post("/api/v1/sharing/lookup", json={"share_code": typed}, headers=user)
    assert r.json() == {"name": "Dr. Salma", "license_number": "TEST-001"}
    share(client, user, d, ["meals"])
    new = client.post(f"{D}/share-code/rotate", headers=d["headers"]).json()["share_code"]
    assert new != d["code"]
    assert client.post("/api/v1/sharing/lookup", json={"share_code": d["code"]}, headers=user).status_code == 404
    assert len(client.get(f"{D}/patients", headers=d["headers"]).json()) == 1  # existing shares go on


def test_share_codes_cannot_be_guessed_quickly(client: TestClient) -> None:  # noqa: F811
    user = person(client)
    clear_rate_limits()
    codes = [
        client.post("/api/v1/sharing/lookup", json={"share_code": "AAAA-AAAA"}, headers=user).status_code
        for _ in range(11)
    ]
    assert codes == [404] * 10 + [429]
    clear_rate_limits()


# ---- Access control (NFR07) ----------------------------------------------------------------------------------------


def test_only_shared_parts_of_people_who_share_are_reachable(client: TestClient) -> None:  # noqa: F811
    d, other = dietitian(client), dietitian(client)
    sharing, stranger = person(client, ["sesame"]), person(client, ["milk"])
    share(client, sharing, d, ["profile"])
    uid, stranger_id = my_id(client, sharing), my_id(client, stranger)

    ok = records(client, d, uid, "profile")
    assert ok.status_code == 200
    assert [a["allergen"] for a in ok.json()["profile"]["allergies"]] == ["sesame"]
    assert "email" not in ok.text and "location" not in ok.text
    for scope in ALL[1:]:
        assert records(client, d, uid, scope).status_code == 403, scope
    answers = [records(client, d, stranger_id, "profile"), records(client, other, uid, "profile"),
               records(client, d, str(uuid.uuid4()), "profile")]  # fmt: skip
    assert {(r.status_code, r.json()["code"]) for r in answers} == {(403, "not_shared")}
    assert [p["user_id"] for p in client.get(f"{D}/patients", headers=d["headers"]).json()] == [uid]
    assert client.get(f"{D}/patients", headers=other["headers"]).json() == []


def test_every_shared_part_can_be_read(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    uid = my_id(client, user)
    at = datetime.now(UTC).isoformat()
    r = client.post("/api/v1/daily-records", json={"records": [{"record_type": "steps", "at": at, "steps": 4000}]},
                    headers=user | key())  # fmt: skip
    assert r.status_code == 201, r.text
    rec = released(client, user)
    share(client, user, d, ALL)
    for scope in ALL:
        r = records(client, d, uid, scope)
        assert r.status_code == 200, r.text
        body = r.json()
        assert [k for k in ("profile", "meals", "daily_records", "medications", "recommendations")
                if body[k] is not None] == [scope]  # fmt: skip
    assert any(x["record_type"] == "steps" for x in records(client, d, uid, "daily_records").json()["daily_records"])
    shown = records(client, d, uid, "recommendations").json()["recommendations"]
    assert [x["recommendation"]["recommendation_id"] for x in shown] == [rec["recommendation_id"]]


def test_revoking_works_on_the_next_request(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    uid, rec = my_id(client, user), released(client, user)
    rid = rec["recommendation_id"]
    permission = share(client, user, d, ALL)
    body, k = {"decision": "approve", "reason": "Good choice."}, key()
    url = f"/api/v1/recommendations/{rid}/review"
    assert client.post(url, json=body, headers=d["headers"] | k).status_code == 201
    assert records(client, d, uid, "meals").status_code == 200

    stranger = person(client)
    revoke = f"/api/v1/sharing/{permission['permission_id']}/revoke"
    assert client.post(revoke, headers=stranger).status_code == 404
    assert client.post(revoke, headers=user).json()["status"] == "revoked"
    assert client.post(revoke, headers=user).json()["status"] == "revoked"

    for scope in ALL:
        assert records(client, d, uid, scope).status_code == 403
    assert client.get(f"{D}/recommendations/{rid}", headers=d["headers"]).status_code == 403
    assert client.get(f"{D}/patients", headers=d["headers"]).json() == []
    assert client.get(f"{D}/reviews/queue", headers=d["headers"]).json() == []
    assert client.post(url, json=body, headers=d["headers"] | k).status_code == 403  # also a repeated old request
    assert client.get(url, headers=user).json()["decision"] == "approve"  # the person keeps the decision


def test_sharing_again_replaces_the_choice_and_a_retry_adds_nothing(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    uid = my_id(client, user)
    k, body = key(), {"share_code": d["code"], "scopes": ["meals", "profile"]}
    first = client.post("/api/v1/sharing", json=body, headers=user | k).json()
    assert first["scopes"] == ["profile", "meals"]
    assert client.post("/api/v1/sharing", json=body, headers=user | k).json() == first
    share(client, user, d, ["meals"])
    assert records(client, d, uid, "profile").status_code == 403
    assert records(client, d, uid, "meals").status_code == 200
    listed = client.get("/api/v1/sharing", headers=user).json()
    assert [(p["status"], p["scopes"]) for p in listed] == [("active", ["meals"]), ("revoked", ["profile", "meals"])]


def test_a_suggestion_does_not_give_away_parts_that_are_not_shared(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client, ["sesame"])
    rec = released(client, user)
    share(client, user, d, ["recommendations"])
    url = f"{D}/recommendations/{rec['recommendation_id']}"
    seen = client.get(url, headers=d["headers"])
    assert "sesame" not in seen.text.casefold()
    checks = {c["check_type"]: c for c in seen.json()["recommendation"]["checks"]}
    assert len(checks) == 5 and checks["allergies"]["result"] == "PASSED"
    assert HIDDEN in checks["allergies"]["text"] and HIDDEN in checks["clinical_limits"]["text"]
    assert HIDDEN not in checks["foods_known"]["text"]
    assert seen.json()["recommendation"]["considered"] == []
    share(client, user, d, ["recommendations", "profile"])
    assert "sesame" in client.get(url, headers=d["headers"]).text.casefold()


# ---- Review (FR37) -------------------------------------------------------------------------------------------------


def test_review_is_optional_and_the_original_never_changes(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    share(client, user, d, ALL)
    rec = released(client, user)  # shown to the person although a dietitian could review it
    rid, url = rec["recommendation_id"], f"/api/v1/recommendations/{rec['recommendation_id']}/review"
    assert client.get(url, headers=user).json() is None
    waiting = client.get(f"{D}/reviews/queue", headers=d["headers"]).json()
    assert [w["recommendation"]["recommendation_id"] for w in waiting] == [rid]
    assert len(waiting[0]["recommendation"]["checks"]) == 5

    assert send(client, d, rid, "approve").status_code == 201
    seen = client.get(url, headers=user).json()
    assert (seen["decision"], seen["reviewer_name"], seen["reviewer_license"]) == ("approve", "Dr. Test", "TEST-001")
    assert seen["reason"] == "Because of the portion size." and seen["reviewed_at"]
    assert read(client, user, rid) == rec
    assert client.get(f"{D}/reviews/queue", headers=d["headers"]).json() == []
    r = send(client, d, rid, "reject")
    assert (r.status_code, r.json()["code"]) == (409, "already_reviewed")


def test_only_one_review_whoever_comes_first(client: TestClient) -> None:  # noqa: F811
    one, two, user = dietitian(client, "Dr. One"), dietitian(client, "Dr. Two"), person(client)
    rid = released(client, user)["recommendation_id"]
    share(client, user, one, ["recommendations"])
    assert send(client, two, rid, "approve").status_code == 403
    share(client, user, two, ["recommendations"])
    assert send(client, one, rid, "approve").status_code == 201
    assert send(client, two, rid, "reject").status_code == 409


def test_a_rejected_meal_is_not_offered_again(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    share(client, user, d, ["recommendations"])
    rec = released(client, user)
    assert send(client, d, rec["recommendation_id"], "reject").status_code == 201
    after = ask(client, user)
    assert {c["meal"]: c["outcome"] for c in after["considered"]}[rec["meal"]["name"]] == "REJECTED"
    assert after["meal"] is None or after["meal"]["name"] != rec["meal"]["name"]


def test_a_revision_with_the_users_allergen_is_blocked(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client, ["sesame"])
    share(client, user, d, ["recommendations"])
    rid = released(client, user)["recommendation_id"]
    r = send(client, d, rid, "revise", [{"food_id": food(client, d, "tahini"), "grams": 30}])
    assert (r.status_code, r.json()["revision_status"]) == (201, "WITHHELD")

    mine = client.get(f"/api/v1/recommendations/{rid}/review", headers=user).json()["revision"]
    failed = {c["check_type"]: c for c in mine["checks"]}["allergies"]
    assert (failed["result"], failed["rule"], mine["status"]) == ("FAILED", "R1", "WITHHELD")
    assert mine["meal"] is None  # a blocked meal is never shown as something to eat
    theirs = client.get(f"{D}/recommendations/{rid}", headers=d["headers"])
    seen = theirs.json()["review"]["revision"]
    said = " ".join([seen["message"] or "", *(f"{c['text']} {c['sources']}" for c in seen["checks"])])
    assert "sesame" not in said.casefold()  # the profile is not shared, so the allergy is not named
    assert {c["check_type"]: c["result"] for c in seen["checks"]}["allergies"] == "FAILED"
    assert theirs.json()["can_review"] is True
    assert len(client.get(f"{D}/reviews/queue", headers=d["headers"]).json()) == 1

    assert send(client, d, rid, "approve").status_code == 201  # the dietitian can correct a stopped revision
    final = client.get(f"/api/v1/recommendations/{rid}/review", headers=user).json()
    assert (final["decision"], final["earlier_attempts"], final["revision"]) == ("approve", 1, None)


def test_a_revision_that_passes_is_shown_beside_the_original_until_the_record_changes(
    client: TestClient,  # noqa: F811
) -> None:
    d, user = dietitian(client), person(client)
    share(client, user, d, ALL)
    rec = released(client, user)
    rid = rec["recommendation_id"]
    half = [{"food_id": i["food_id"], "grams": round(i["grams"] / 2, 1)} for i in rec["meal"]["items"]]
    r = send(client, d, rid, "revise", half)
    assert (r.status_code, r.json()["revision_status"]) == (201, "RELEASED"), r.text
    url = f"/api/v1/recommendations/{rid}/review"
    seen = client.get(url, headers=user).json()["revision"]
    assert [i["grams"] for i in seen["meal"]["items"]] == [i["grams"] for i in half]
    assert len(seen["checks"]) == 5 and all(c["result"] in ("PASSED", "NOT_APPLICABLE") for c in seen["checks"])
    assert read(client, user, rid) == rec

    save(client, user, {"allergies": {"declared": "listed", "items": ["milk"]}})
    late = client.get(url, headers=user).json()["revision"]
    assert late["status"] == "OUTDATED" and "allergies" in late["outdated_reason"]


def test_a_revision_never_relaxes_a_dietary_rule(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client, preferences={"dietary_rule": ["vegetarian"]})
    share(client, user, d, ALL)
    rid = released(client, user)["recommendation_id"]
    r = send(client, d, rid, "revise", [{"food_id": food(client, d, "chicken breast"), "grams": 100}])
    assert r.json()["revision_status"] == "WITHHELD"
    shown = client.get(f"/api/v1/recommendations/{rid}/review", headers=user).json()["revision"]
    assert "vegetarian" in shown["message"]


def test_a_food_the_graph_does_not_know_is_not_cleared(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    share(client, user, d, ["recommendations"])
    rid = released(client, user)["recommendation_id"]
    known = {f["food_id"] for f in client.get(f"{D}/foods", headers=d["headers"]).json()}
    every = [str(r[0]) for r in rows("SELECT food_id FROM food")]
    unknown = next(f for f in every if f not in known)
    r = send(client, d, rid, "revise", [{"food_id": unknown, "grams": 100}])
    assert r.json()["revision_status"] == "WITHHELD"
    r = send(client, d, rid, "revise", [{"food_id": str(uuid.uuid4()), "grams": 100}])
    assert (r.status_code, r.json()["code"]) == (422, "unknown_food")


def test_what_a_review_must_contain(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client)
    share(client, user, d, ["recommendations"])
    rid = released(client, user)["recommendation_id"]
    url = f"/api/v1/recommendations/{rid}/review"
    for body in (
        {"decision": "approve", "reason": "  "},
        {"decision": "revise", "reason": "Too much."},
        {"decision": "approve", "reason": "Fine.", "revised_items": [{"food_id": str(uuid.uuid4()), "grams": 10}]},
        {"decision": "revise", "reason": "Less.", "revised_items": [{"food_id": str(uuid.uuid4()), "grams": 0}]},
    ):
        assert client.post(url, json=body, headers=d["headers"] | key()).status_code == 422, body
    assert client.post(url, json={"decision": "approve", "reason": "Fine."}, headers=d["headers"]).status_code == 400
    assert client.post(url, json={"decision": "approve", "reason": "Fine."}, headers=user | key()).status_code == 403
    save(client, user, {"allergies": {"declared": "listed", "items": ["milk"]}})
    r = send(client, d, rid, "approve")
    assert (r.status_code, r.json()["code"]) == (409, "not_current")


# ---- Account deletion (NFR09) --------------------------------------------------------------------------------------


def end_access(user_id: str) -> int:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings
    from app.sharing.access import end_access_for_account

    async def go() -> int:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with async_sessionmaker(engine)() as db, db.begin():
                return await end_access_for_account(db, uuid.UUID(user_id))
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_account_deletion_can_end_all_access_at_once(client: TestClient) -> None:  # noqa: F811
    one, two, user, other = dietitian(client), dietitian(client), person(client), person(client)
    uid = my_id(client, user)
    share(client, user, one, ALL)
    share(client, user, two, ["meals"])
    share(client, other, one, ["meals"])
    assert end_access(uid) == 2
    assert records(client, one, uid, "profile").status_code == 403
    assert records(client, two, uid, "meals").status_code == 403
    assert records(client, one, my_id(client, other), "meals").status_code == 200  # nobody else is affected

    account = str(client.get("/api/v1/auth/me", headers=one["headers"]).json()["user_id"])
    assert end_access(account) == 1
    clear_rate_limits()
    r = client.post("/api/v1/sharing/lookup", json={"share_code": one["code"]}, headers=user)
    assert r.status_code == 404


def test_the_audit_trail_names_actions_without_personal_content(client: TestClient) -> None:  # noqa: F811
    d, user = dietitian(client), person(client, ["sesame"])
    uid = my_id(client, user)
    share(client, user, d, ["profile"])
    records(client, d, uid, "profile")
    found = rows("SELECT action, target FROM audit_event WHERE target = :t", t=f"user:{uid}")
    assert ("view_profile", f"user:{uid}") in [tuple(r) for r in found]
    assert not any("sesame" in f"{r[0]}{r[1]}" for r in found)


def test_register_refuses_an_email_already_in_use(client: TestClient) -> None:  # noqa: F811
    clear_rate_limits()
    taken = register(client)["email"]
    body = {"name": "D", "email": taken, "password": PASSWORD, "license_number": "X-1"}
    assert client.post(f"{D}/register", json=body).status_code == 409
