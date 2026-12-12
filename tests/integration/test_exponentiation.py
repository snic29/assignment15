"""
Integration tests for the exponentiation calculation type.

Exercises every calculation route (POST, GET, PUT, PATCH, DELETE) with
exponentiation through FastAPI's TestClient, and checks the rows in the test
database, including that they load back as the Exponentiation subclass.
"""
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.calculation import Calculation, Exponentiation
from tests.conftest import TestingSessionLocal

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(client) -> dict:
    """Register and log in a fresh user; return the Authorization header."""
    suffix = uuid4().hex[:10]
    user = {
        "first_name": "Exp", "last_name": "Tester",
        "email": f"exp.{suffix}@example.com", "username": f"exp_{suffix}",
        "password": PASSWORD, "confirm_password": PASSWORD,
    }
    assert client.post("/users/register", json=user).status_code == 201
    r = client.post("/users/login", json={"username": user["username"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _stored(calc_id: str) -> Calculation:
    """Load the row fresh, in a new session."""
    with TestingSessionLocal() as session:
        calc = session.query(Calculation).filter(Calculation.id == UUID(calc_id)).one_or_none()
        if calc is not None:
            session.expunge(calc)
        return calc


def _create(client, auth, calc_type="exponentiation", inputs=(2, 10)):
    return client.post("/calculations", json={"type": calc_type, "inputs": list(inputs)},
                       headers=auth)


# ---------------------------------------------------------------------------
# Create (POST)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "inputs, expected",
    [([2, 10], 1024), ([9, 0.5], 3), ([2, -2], 0.25), ([-3, 3], -27), ([7, 0], 1)],
)
def test_create_exponentiation_stores_result(client, auth, inputs, expected):
    r = _create(client, auth, inputs=inputs)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["type"] == "exponentiation"
    assert body["result"] == pytest.approx(expected)

    stored = _stored(body["id"])
    assert isinstance(stored, Exponentiation)  # polymorphic load picks the subclass
    assert stored.type == "exponentiation"
    assert stored.inputs == inputs
    assert stored.result == pytest.approx(expected)


def test_create_accepts_type_in_any_case(client, auth):
    r = _create(client, auth, calc_type="Exponentiation", inputs=[3, 2])
    assert r.status_code == 201
    assert r.json()["type"] == "exponentiation"


@pytest.mark.parametrize(
    "inputs, message",
    [
        ([2, 3, 4], "exactly two numbers"),
        ([2], "at least 2"),
        ([0, -1], "zero to a negative power"),
        ([-8, 0.5], "fractional power"),
        ([10, 400], "too large"),
    ],
)
def test_create_invalid_exponentiation_returns_422(client, auth, inputs, message):
    r = _create(client, auth, inputs=inputs)
    assert r.status_code == 422
    assert message in r.text
    assert client.get("/calculations", headers=auth).json() == []


# ---------------------------------------------------------------------------
# Browse / Read (GET)
# ---------------------------------------------------------------------------
def test_browse_and_read_exponentiation(client, auth):
    created = _create(client, auth, inputs=[5, 3]).json()

    listed = client.get("/calculations", headers=auth).json()
    assert [(c["id"], c["type"], c["result"]) for c in listed] == [
        (created["id"], "exponentiation", 125)
    ]
    one = client.get(f"/calculations/{created['id']}", headers=auth).json()
    assert one["inputs"] == [5, 3] and one["result"] == 125


# ---------------------------------------------------------------------------
# Edit (PUT / PATCH)
# ---------------------------------------------------------------------------
def test_patch_inputs_recomputes_power(client, auth):
    calc = _create(client, auth, inputs=[2, 3]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"inputs": [3, 4]}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 81
    assert _stored(calc["id"]).result == 81


def test_put_switches_another_type_to_exponentiation(client, auth):
    calc = _create(client, auth, calc_type="addition", inputs=[2, 5]).json()
    r = client.put(f"/calculations/{calc['id']}",
                   json={"type": "exponentiation", "inputs": [2, 5]}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 32

    stored = _stored(calc["id"])
    assert isinstance(stored, Exponentiation)
    assert stored.result == 32


def test_patch_type_only_to_exponentiation_uses_stored_inputs(client, auth):
    calc = _create(client, auth, calc_type="multiplication", inputs=[4, 0.5]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"type": "exponentiation"},
                     headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 2  # 4 ^ 0.5


def test_patch_type_to_exponentiation_with_three_stored_inputs_returns_400(client, auth):
    calc = _create(client, auth, calc_type="addition", inputs=[1, 2, 3]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"type": "exponentiation"},
                     headers=auth)
    assert r.status_code == 400
    assert "exactly two numbers" in r.json()["detail"]

    stored = _stored(calc["id"])  # unchanged
    assert stored.type == "addition" and stored.result == 6


@pytest.mark.parametrize(
    "inputs, message",
    [([0, -3], "zero to a negative power"), ([-2, 1.5], "fractional power"),
     ([1e10, 1e10], "too large"), ([2, 3, 4], "exactly two numbers")],
)
def test_patch_invalid_inputs_returns_400_and_keeps_row(client, auth, inputs, message):
    calc = _create(client, auth, inputs=[2, 3]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"inputs": inputs}, headers=auth)
    assert r.status_code == 400
    assert message in r.json()["detail"]

    stored = _stored(calc["id"])
    assert stored.inputs == [2, 3] and stored.result == 8


def test_put_invalid_exponentiation_returns_422(client, auth):
    calc = _create(client, auth, calc_type="addition", inputs=[1, 2]).json()
    r = client.put(f"/calculations/{calc['id']}",
                   json={"type": "exponentiation", "inputs": [0, -1]}, headers=auth)
    assert r.status_code == 422
    assert _stored(calc["id"]).type == "addition"


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------
def test_delete_exponentiation(client, auth):
    calc = _create(client, auth).json()
    assert client.delete(f"/calculations/{calc['id']}", headers=auth).status_code == 204
    assert _stored(calc["id"]) is None
