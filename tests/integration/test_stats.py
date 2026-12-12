"""
Integration tests for GET /calculations/stats.

Calls the route in-process with FastAPI's TestClient against the test database,
and checks that the report follows the stored calculations through adds, edits
and deletes, and only ever counts the caller's own calculations.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _new_user(client) -> dict:
    """Register and log in a fresh user; return the Authorization header."""
    suffix = uuid4().hex[:10]
    user = {
        "first_name": "Stat", "last_name": "Tester",
        "email": f"stat.{suffix}@example.com", "username": f"stat_{suffix}",
        "password": PASSWORD, "confirm_password": PASSWORD,
    }
    assert client.post("/users/register", json=user).status_code == 201
    r = client.post("/users/login", json={"username": user["username"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client) -> dict:
    return _new_user(client)


def _create(client, auth, calc_type, inputs) -> dict:
    r = client.post("/calculations", json={"type": calc_type, "inputs": inputs}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _stats(client, auth) -> dict:
    r = client.get("/calculations/stats", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_new_user_has_empty_stats(client, auth):
    stats = _stats(client, auth)
    assert stats["total_calculations"] == 0
    assert stats["total_operands"] == 0
    assert stats["average_operands"] is None
    assert "average_result" not in stats
    assert stats["most_used_type"] is None
    assert set(stats["by_type"].values()) == {0}
    assert stats["first_calculation_at"] is None and stats["last_calculation_at"] is None


def test_stats_summarize_stored_calculations(client, auth):
    _create(client, auth, "addition", [1, 2, 3])        # 6
    _create(client, auth, "addition", [10, 10])         # 20
    _create(client, auth, "division", [100, 4])         # 25
    _create(client, auth, "exponentiation", [2, 5])     # 32

    stats = _stats(client, auth)
    assert stats["total_calculations"] == 4
    assert stats["total_operands"] == 9
    assert stats["average_operands"] == pytest.approx(9 / 4)
    assert stats["most_used_type"] == "addition"
    assert stats["by_type"] == {
        "addition": 2, "subtraction": 0, "multiplication": 0,
        "division": 1, "exponentiation": 1, "modulus": 0,
    }
    assert stats["first_calculation_at"] <= stats["last_calculation_at"]


def test_stats_follow_edits(client, auth):
    calc = _create(client, auth, "addition", [2, 3])
    r = client.put(f"/calculations/{calc['id']}",
                   json={"type": "multiplication", "inputs": [2, 3, 4]}, headers=auth)
    assert r.status_code == 200

    stats = _stats(client, auth)
    assert stats["by_type"]["addition"] == 0
    assert stats["by_type"]["multiplication"] == 1
    assert stats["most_used_type"] == "multiplication"
    assert stats["total_operands"] == 3


def test_stats_follow_deletes(client, auth):
    _create(client, auth, "subtraction", [10, 4])
    gone = _create(client, auth, "modulus", [17, 5])
    assert client.delete(f"/calculations/{gone['id']}", headers=auth).status_code == 204

    stats = _stats(client, auth)
    assert stats["total_calculations"] == 1
    assert stats["by_type"]["modulus"] == 0
    assert stats["most_used_type"] == "subtraction"
    assert stats["total_operands"] == 2


def test_tie_goes_to_most_recently_used_type(client, auth):
    """Each tie is set up so the type order alone would pick a different answer."""
    _create(client, auth, "subtraction", [9, 4])
    _create(client, auth, "modulus", [17, 5])      # tied 1-1, modulus most recent
    assert _stats(client, auth)["most_used_type"] == "modulus"

    _create(client, auth, "division", [8, 2])
    _create(client, auth, "division", [9, 3])      # division ahead 2-1-1
    assert _stats(client, auth)["most_used_type"] == "division"

    _create(client, auth, "division", [6, 2])      # division 3, others 1
    _create(client, auth, "subtraction", [7, 2])   # newer, but fewer: count wins
    assert _stats(client, auth)["most_used_type"] == "division"

    _create(client, auth, "modulus", [8, 3])
    _create(client, auth, "modulus", [5, 3])       # 3-3 with division, modulus most recent
    assert _stats(client, auth)["most_used_type"] == "modulus"


def test_stats_only_count_own_calculations(client, auth):
    other = _new_user(client)
    _create(client, other, "multiplication", [3, 3])
    _create(client, other, "multiplication", [4, 4])
    _create(client, auth, "addition", [1, 1])

    mine = _stats(client, auth)
    assert mine["total_calculations"] == 1
    assert mine["by_type"]["multiplication"] == 0
    theirs = _stats(client, other)
    assert theirs["total_calculations"] == 2


def test_stats_path_is_not_taken_as_a_calculation_id(client, auth):
    """/calculations/stats is declared before /calculations/{calc_id}."""
    r = client.get("/calculations/stats", headers=auth)
    assert r.status_code == 200
    assert "Invalid calculation id" not in r.text


def test_stats_require_a_token(client):
    assert client.get("/calculations/stats").status_code == 401
    r = client.get("/calculations/stats", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401
