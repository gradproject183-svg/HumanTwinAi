"""Integration tests: C1 mock contract, authentication, ownership, retries, history isolation."""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, register, services_up
from tests.test_inc06a_stub_unit import body

pytestmark = pytest.mark.integration
if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start docker compose).", allow_module_level=True)

URL = "/api/v1/simulation"
API_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    from app.main import create_app

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ.copy())
    clear_rate_limits()
    with TestClient(create_app()) as c:
        yield c
    clear_rate_limits()


def person(client: TestClient) -> dict[str, str]:
    headers: dict[str, str] = register(client)["headers"]
    r = client.put(
        "/api/v1/profile", headers=headers | key(),
        json={"date_of_birth": "1995-01-01", "sex": "female", "height_cm": 165, "weight_kg": 65,
              "allergies": {"declared": "none"}},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    return headers


def create_run(client: TestClient, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    r = client.post(f"{URL}/runs", headers=headers, json=payload)
    assert r.status_code == 202, r.text
    result: dict[str, Any] = r.json()
    return result


def test_contract_ownership_idempotency_and_comparison(client: TestClient) -> None:
    assert client.get(f"{URL}/eligibility").status_code == 401
    alice, bob = person(client), person(client)
    eligibility = client.get(f"{URL}/eligibility", headers=alice)
    assert eligibility.status_code == 200 and eligibility.json()["mock"]
    version = client.get("/api/v1/twin", headers=alice).json()["current_version"]
    k, payload = key(), body()
    assert client.post(f"{URL}/runs", headers=alice, json=payload).status_code == 400
    result = create_run(client, alice | k, payload)
    assert create_run(client, alice | k, payload) == result
    assert client.post(f"{URL}/runs", headers=alice | k, json=body()).status_code == 409

    rid = result["run_id"]
    read = client.get(f"{URL}/runs/{rid}", headers=alice)
    assert read.status_code == 200 and read.json()["mock"]
    assert read.json()["twin_version"] == version
    assert client.get(f"{URL}/runs/{rid}", headers=bob).status_code == 404
    job = client.get(f"/api/v1/jobs/{result['job_id']}", headers=alice)
    assert job.status_code == 200 and job.json()["status"] == "finished"
    assert client.get(f"/api/v1/jobs/{result['job_id']}", headers=bob).status_code == 404

    save = {"run_id": rid, "note": "Mock comparison"}
    assert client.post(f"{URL}/comparisons", json=save, headers=bob | key()).status_code == 404
    k2 = key()
    a = client.post(f"{URL}/comparisons", json=save, headers=alice | k2)
    b = client.post(f"{URL}/comparisons", json=save, headers=alice | k2)
    assert a.status_code == 201 and a.json() == b.json()
    assert client.get(f"{URL}/comparisons", headers=alice).json() == [a.json()]
    assert client.get(f"{URL}/comparisons", headers=bob).json() == []
    assert client.get("/api/v1/twin", headers=alice).json()["current_version"] == version
