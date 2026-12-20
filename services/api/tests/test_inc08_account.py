"""INC-08 (P8B, NFR09): account deletion leaves nothing of the person behind, and the privacy facts are true."""

import asyncio
import os
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.db.base import Base
from app.db.models import (
    DailyRecord,
    Dietitian,
    Feedback,
    Job,
    MealAnalysis,
    MealComparison,
    ProfessionalReview,
    SharingPermission,
    SimulationRun,
)
from app.media.storage import StorageService
from tests.helpers import PASSWORD, clear_rate_limits, key, load_reference_data, register, services_up

pytestmark = pytest.mark.integration

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

API_DIR = Path(__file__).resolve().parents[1]
DELETE = "/api/v1/account/delete"
# Shared reference data and the tables of other people; everything else holds records of a user.
NOT_PERSONAL = {
    "food", "food_nutrient", "food_portion", "food_alias", "drug", "evidence", "catalogue_meal",
    "catalogue_meal_item", "dietitian", "audit_event",
}  # fmt: skip
NO_FOREIGN_KEY = {"idempotency_key", "job"}  # hold a user_id without a foreign key: deleted by hand in the endpoint


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ.copy())
    load_reference_data()
    from app.main import create_app

    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c
    clear_rate_limits()


@pytest.fixture(autouse=True)
def scheduled(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Runs recommendation jobs at once and records scheduled ones."""
    from app.jobs import queue
    from app.recommend import job

    calls: list[tuple[Any, ...]] = []

    class Later:
        def enqueue_in(self, *args: Any) -> None:
            calls.append(args)

    def now(func_path: str, job_id: str, timeout_s: int, **kwargs: Any) -> None:
        t = threading.Thread(target=job.run_recommendation, kwargs=kwargs)
        t.start()
        t.join()

    monkeypatch.setattr(queue, "enqueue", now)
    monkeypatch.setattr(queue, "get_queue", Later)
    clear_rate_limits()
    return calls


def run(work: Any) -> Any:
    async def go() -> Any:
        engine = create_async_engine(get_settings().database_url)
        try:
            async with async_sessionmaker(engine)() as db, db.begin():
                return await work(db)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def tables() -> list[str]:
    return sorted(Base.metadata.tables)


def counts() -> dict[str, int]:
    async def work(db: Any) -> dict[str, int]:
        return {t: await db.scalar(text(f'SELECT count(*) FROM "{t}"')) for t in tables()}  # noqa: S608

    out: dict[str, int] = run(work)
    return out


def mentions(*values: str) -> dict[str, int]:
    """Tables where any row, read as text, contains one of the values."""

    async def work(db: Any) -> dict[str, int]:
        out = {}
        for t in tables():
            n = await db.scalar(
                text(f'SELECT count(*) FROM "{t}" x WHERE x::text ILIKE ANY(:v)'),  # noqa: S608
                {"v": [f"%{v}%" for v in values]},
            )
            if n:
                out[t] = n
        return out

    found: dict[str, int] = run(work)
    return found


def ok(r: Any) -> Any:
    assert r.status_code < 300, r.text
    return r.json() if r.content else None


def full_account(client: TestClient) -> dict[str, Any]:
    """An account with a row in every table that can hold a person's records, and two stored photos."""
    user = register(client, "Deletable Person")
    h, uid = user["headers"], uuid.UUID(user["user"]["user_id"])
    ok(client.put("/api/v1/profile", headers=h | key(), json={
        "date_of_birth": "1996-05-01", "sex": "female", "height_cm": 165, "weight_kg": 62,
        "allergies": {"declared": "listed", "items": ["kiwi"]},
        "conditions": {"declared": "listed", "items": ["marker-condition"]},
        "preferences": {"like": ["marker-food"]},
    }))  # fmt: skip
    ok(client.put("/api/v1/profile", headers=h | key(), json={
        "allergies": {"declared": "none"}, "conditions": {"declared": "none"}}))  # fmt: skip
    ok(client.post("/api/v1/profile/goals", headers=h | key(), json={"goal_type": "weight_maintenance"}))
    ok(client.post("/api/v1/profile/labs", headers=h | key(), json={
        "test_name": "marker-lab", "value": 5, "unit": "mmol/L", "test_date": "2026-01-02"}))  # fmt: skip
    food = client.get("/api/v1/foods/search", params={"q": "169757"}, headers=h).json()["results"][0]["food_id"]
    body = {
        "meal_time": (datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
        "items": [{"food_id": food, "grams": 50}],
    }
    meal = ok(client.post("/api/v1/meals", headers=h | key(), json=body))["meal"]["meal_id"]
    ok(client.put(f"/api/v1/meals/{meal}", headers=h | key(), json=body))  # history: a replaced record
    confirmed, draft = (ok(client.post("/api/v1/photo-meals", headers=h | key()))["draft_id"] for _ in range(2))
    ok(client.post(f"/api/v1/photo-meals/{confirmed}/confirm", headers=h | key(), json=body | {"confirm_new": True}))
    rec = ok(client.post("/api/v1/recommendations", headers=h | key(), json={
        "meal_type": "lunch", "local_time": datetime.now(UTC).isoformat()}))["recommendation_id"]  # fmt: skip
    ok(client.post("/api/v1/medications", headers=h | key(), json={"name": "marker-medicine"}))

    async def rest(db: Any) -> list[str]:  # tables no endpoint writes yet (INC-05 to INC-07), or only the worker
        state = await db.scalar(
            text("SELECT state_id FROM twin_state JOIN digital_twin USING (twin_id) WHERE user_id = :u LIMIT 1"),
            {"u": uid},
        )
        now = datetime.now(UTC)
        diet, perm = uuid.uuid4(), uuid.uuid4()
        db.add(Dietitian(dietitian_id=diet, name="D", email=f"{diet}@example.com"))
        await db.flush()
        db.add(SharingPermission(permission_id=perm, user_id=uid, dietitian_id=diet))
        await db.flush()
        db.add_all([
            DailyRecord(user_id=uid, record_type="sleep", value=7, unit="h", event_time=now),
            Feedback(user_id=uid, recommendation_id=uuid.UUID(rec), adherence_status="followed", event_time=now),
            ProfessionalReview(recommendation_id=uuid.UUID(rec), dietitian_id=diet, permission_id=perm,
                               decision="approve", reason="r"),
            SimulationRun(user_id=uid, state_id=state, kind="day_effect", inputs={}, model_id="m", model_version="1"),
            MealComparison(state_id=state, original={}, alternative={}),
            MealAnalysis(meal_id=uuid.UUID(confirmed), user_id=uid, status="done"),
            Job(kind="ping", user_id=uid),
        ])  # fmt: skip
        await db.flush()
        q = "SELECT photo_key FROM meal WHERE user_id = :u AND photo_key IS NOT NULL"
        return list((await db.scalars(text(q), {"u": uid})).all())

    user["photos"] = run(rest)
    assert len(user["photos"]) == 2 and draft
    for k in user["photos"]:
        StorageService().put_bytes(k, b"photo")
    return user


def delete(client: TestClient, user: dict[str, Any], password: str = PASSWORD) -> Any:
    return client.post(DELETE, json={"password": password}, headers=user["headers"])


def test_nothing_of_the_person_is_left_and_others_are_untouched(
    client: TestClient, scheduled: list[tuple[Any, ...]]
) -> None:
    other = full_account(client)
    other_ids = (other["user"]["user_id"], other["email"])
    empty = counts()
    user = full_account(client)
    filled = counts()
    personal = set(tables()) - NOT_PERSONAL
    assert {t for t in personal if filled[t] == empty[t]} == set(), "the test account must have a row in every table"
    others_before = mentions(*other_ids)
    ids = (user["user"]["user_id"], user["email"], *user["photos"])
    assert "idempotency_key" in mentions(*ids) and "audit_event" in mentions(*ids)
    scheduled.clear()

    r = delete(client, user)
    assert (r.status_code, r.content) == (204, b""), r.text

    assert mentions(*ids) == {}
    after = counts()
    assert {t: after[t] - empty[t] for t in personal if after[t] != empty[t]} == {}
    assert [StorageService().size(k) for k in user["photos"]] == [None, None]
    assert mentions(*other_ids) == others_before
    assert all(StorageService().size(k) for k in other["photos"])
    # the upload link of the unfinished photo may still work for a few minutes: a second sweep is planned
    (wait, func, keys), = scheduled  # fmt: skip
    assert func == "app.account.photos.delete_photos" and len(keys) == 1 and keys[0] in user["photos"]
    assert wait.total_seconds() > get_settings().signed_url_seconds


def test_the_session_ends_and_the_email_can_be_used_again(client: TestClient) -> None:
    user = register(client)
    assert delete(client, user).status_code == 204
    assert client.get("/api/v1/profile", headers=user["headers"]).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
    login = {"email": user["email"], "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=login).status_code == 401
    assert client.post("/api/v1/auth/register", json=login | {"name": "New"}).status_code == 201


def test_a_wrong_password_deletes_nothing_and_is_limited(client: TestClient) -> None:
    user = register(client)
    r = delete(client, user, "not the password")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_password")
    assert client.get("/api/v1/profile", headers=user["headers"]).status_code == 200
    for _ in range(get_settings().login_failures_per_email):
        r = delete(client, user, "not the password")
    assert r.status_code == 429
    assert client.post(DELETE, json={"password": PASSWORD}).status_code == 401


def test_the_account_is_kept_when_photos_cannot_be_deleted(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    user = full_account(client)
    before = mentions(user["user"]["user_id"])

    def down(self: Any, k: str) -> None:
        raise ConnectionError("storage down")

    with monkeypatch.context() as m:
        m.setattr(StorageService, "delete", down)
        r = delete(client, user)
    assert (r.status_code, r.json()["code"]) == (503, "storage_unavailable")
    assert mentions(user["user"]["user_id"]) == before
    assert delete(client, user).status_code == 204


def test_every_table_with_a_user_follows_the_user_row() -> None:
    """A new table with a user_id needs ON DELETE CASCADE, or must be deleted by hand and listed here."""
    loose = set()
    for name, table in Base.metadata.tables.items():
        if name == "user" or "user_id" not in table.c:
            continue
        cascades = any(
            fk.column.table.name == "user" and fk.ondelete == "CASCADE" for fk in table.c.user_id.foreign_keys
        )
        if not cascades:
            loose.add(name)
    assert loose == NO_FOREIGN_KEY


@pytest.mark.parametrize(
    ("mode", "where", "provider"), [("none", "off", None), ("ollama", "own_server", None), ("groq", "cloud", "Groq")]
)
def test_privacy_facts_follow_the_settings(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, mode: str, where: str, provider: str | None
) -> None:
    monkeypatch.setattr(get_settings(), "meal_analyzer", mode)
    facts = client.get("/api/v1/privacy").json()  # no sign-in: people read it before they sign up
    assert (facts["photo_analysis"], facts["photo_provider"]) == (where, provider)
    assert facts["draft_photo_hours"] == get_settings().draft_photo_hours
    assert date.fromisoformat(facts["updated"])


@pytest.mark.parametrize(
    ("enabled", "provider", "where", "company"),
    [(False, "groq", "off", None), (True, "ollama", "own_server", None), (True, "groq", "cloud", "Groq")],
)
def test_privacy_facts_say_where_quick_add_sentences_go(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, enabled: bool, provider: str, where: str, company: str | None
) -> None:
    monkeypatch.setattr(get_settings(), "llm_enabled", enabled)
    monkeypatch.setattr(get_settings(), "llm_provider", provider)
    facts = client.get("/api/v1/privacy").json()
    assert (facts["sentence_reading"], facts["sentence_provider"]) == (where, company)
