"""Integration tests against real PostgreSQL, Redis and MinIO (docker compose, or CI service containers).

Run locally with the stack up:  uv run pytest -m integration
They are skipped automatically when the services are not reachable.
"""

import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, register, services_up

pytestmark = pytest.mark.integration

API_DIR = Path(__file__).resolve().parents[1]


if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)


def _alembic(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API_DIR, check=True, env=os.environ.copy())


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    _alembic("upgrade", "head")
    from app.main import create_app

    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c


def _tables(client: TestClient) -> set[str]:
    import asyncio

    import asyncpg

    from app.core.config import get_settings

    async def fetch() -> set[str]:
        conn = await asyncpg.connect(get_settings().database_url.replace("postgresql+asyncpg", "postgresql"))
        rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        await conn.close()
        return {r["tablename"] for r in rows}

    return asyncio.run(fetch())


def test_migrations_create_every_table_and_round_trip(client: TestClient) -> None:
    from app.db.models import ERD1_TABLES, EXTENSION_TABLES

    expected = ERD1_TABLES | EXTENSION_TABLES | {"alembic_version"}
    assert _tables(client) == expected
    _alembic("downgrade", "base")
    assert _tables(client) == {"alembic_version"}
    _alembic("upgrade", "head")
    assert _tables(client) == expected


def test_health_all_up_with_kg_counts(client: TestClient) -> None:
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok", body
    assert body["services"]["database"]["detail"]["pgvector"]
    assert body["services"]["storage"]["detail"]["private"] is True
    assert body["services"]["kg"]["detail"]["counts"] == {
        "foods": 30020,
        "drugs": 1507,
        "studies": 23531,
        "products": 73,
        "allergen_links": 14,
    }


def test_ping_job_completes_in_worker(client: TestClient) -> None:
    me = register(client)
    r = client.post("/api/v1/jobs/ping", headers=me["headers"] | key())
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    assert r.json()["status"] == "queued"

    from app.core.config import get_settings

    # A burst worker processes what is queued and exits. When the compose `worker` service is running it may
    # take the job first; either way the job must finish.
    subprocess.run(
        [sys.executable, "-m", "rq.cli", "worker", "--burst", "--url", get_settings().redis_url, "humantwin"],
        cwd=API_DIR,
        check=True,
        timeout=60,
        capture_output=True,
    )
    deadline = time.time() + 10
    status = None
    while time.time() < deadline:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=me["headers"]).json()
        status = body["status"]
        if status == "finished":
            assert body["result"]["pong"] is True and body["finished_at"]
            break
        time.sleep(0.3)
    assert status == "finished"
    other = register(client)
    assert client.get(f"/api/v1/jobs/{job_id}", headers=other["headers"]).status_code == 404  # NFR07


def test_unknown_job_is_404(client: TestClient) -> None:
    r = client.get(f"/api/v1/jobs/{uuid.uuid4()}", headers=register(client)["headers"])
    assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_storage_signed_urls_and_private_bucket(client: TestClient) -> None:
    import httpx

    from app.media.storage import StorageService

    s = StorageService()
    key = s.new_key("integration-test")
    assert "integration-test/" in key and key.endswith(".jpg")
    s.put_bytes(key, b"\xff\xd8\xff test bytes")
    try:
        unsigned = httpx.get(f"{s.s.s3_endpoint}/{s.s.s3_bucket}/{key}")
        assert unsigned.status_code == 403  # private: no anonymous reads
        signed = httpx.get(s.download_url(key))  # as the phone gets it: the signature covers the host
        assert signed.status_code == 200 and signed.content.endswith(b"test bytes")
    finally:
        s.delete(key)
