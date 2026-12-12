"""
Integration tests for the modulus calculation type.

Exercises every calculation route (POST, GET, PUT, PATCH, DELETE) with modulus
through FastAPI's TestClient, and checks the rows in the test database,
including that they load back as the Modulus subclass.
"""
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.calculation import Calculation, Modulus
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
        "first_name": "Mod", "last_name": "Tester",
        "email": f"mod.{suffix}@example.com", "username": f"mod_{suffix}",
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


def _create(client, auth, calc_type="modulus", inputs=(17, 5)):
    return client.post("/calculations", json={"type": calc_type, "inputs": list(inputs)},
                       headers=auth)


# ---------------------------------------------------------------------------
# Create (POST)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "inputs, expected",
    [([17, 5], 2), ([100, 7, 3], 2), ([7.5, 2], 1.5), ([-7, 3], 2), ([0, 4], 0)],
)
def test_create_modulus_stores_result(client, auth, inputs, expected):
    r = _create(client, auth, inputs=inputs)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["type"] == "modulus"
    assert body["result"] == pytest.approx(expected)

    stored = _stored(body["id"])
    assert isinstance(stored, Modulus)  # polymorphic load picks the subclass
    assert stored.inputs == inputs
    assert stored.result == pytest.approx(expected)


@pytest.mark.parametrize("inputs", [[10, 0], [10, 3, 0]])
def test_create_modulus_by_zero_returns_422(client, auth, inputs):
    r = _create(client, auth, inputs=inputs)
    assert r.status_code == 422
    assert "modulus by zero" in r.text
    assert client.get("/calculations", headers=auth).json() == []


def test_create_modulus_with_one_input_returns_422(client, auth):
    assert _create(client, auth, inputs=[5]).status_code == 422


# ---------------------------------------------------------------------------
# Browse / Read (GET)
# ---------------------------------------------------------------------------
def test_browse_and_read_modulus(client, auth):
    created = _create(client, auth, inputs=[29, 6]).json()

    listed = client.get("/calculations", headers=auth).json()
    assert [(c["id"], c["type"], c["result"]) for c in listed] == [
        (created["id"], "modulus", 5)
    ]
    one = client.get(f"/calculations/{created['id']}", headers=auth).json()
    assert one["inputs"] == [29, 6] and one["result"] == 5


# ---------------------------------------------------------------------------
# Edit (PUT / PATCH)
# ---------------------------------------------------------------------------
def test_patch_inputs_recomputes_modulus(client, auth):
    calc = _create(client, auth, inputs=[17, 5]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"inputs": [50, 8, 3]}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 2  # (50 % 8) % 3 = 2 % 3
    assert _stored(calc["id"]).result == 2


def test_put_switches_another_type_to_modulus(client, auth):
    calc = _create(client, auth, calc_type="division", inputs=[20, 6]).json()
    r = client.put(f"/calculations/{calc['id']}",
                   json={"type": "modulus", "inputs": [20, 6]}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 2

    stored = _stored(calc["id"])
    assert isinstance(stored, Modulus)
    assert stored.result == 2


def test_patch_type_only_to_modulus_uses_stored_inputs(client, auth):
    calc = _create(client, auth, calc_type="addition", inputs=[23, 7, 4]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"type": "modulus"}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == 2  # (23 % 7) % 4 = 2 % 4


def test_patch_type_to_modulus_with_stored_zero_returns_400(client, auth):
    """addition allows a zero anywhere; switching that row to modulus must fail."""
    calc = _create(client, auth, calc_type="addition", inputs=[5, 0]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"type": "modulus"}, headers=auth)
    assert r.status_code == 400
    assert "modulus by zero" in r.json()["detail"]

    stored = _stored(calc["id"])  # unchanged
    assert stored.type == "addition" and stored.result == 5


def test_patch_modulus_by_zero_returns_400_and_keeps_row(client, auth):
    calc = _create(client, auth, inputs=[17, 5]).json()
    r = client.patch(f"/calculations/{calc['id']}", json={"inputs": [17, 0]}, headers=auth)
    assert r.status_code == 400
    assert "modulus by zero" in r.json()["detail"]

    stored = _stored(calc["id"])
    assert stored.inputs == [17, 5] and stored.result == 2


def test_put_modulus_by_zero_returns_422(client, auth):
    calc = _create(client, auth, calc_type="addition", inputs=[1, 2]).json()
    r = client.put(f"/calculations/{calc['id']}",
                   json={"type": "modulus", "inputs": [9, 0]}, headers=auth)
    assert r.status_code == 422
    assert _stored(calc["id"]).type == "addition"


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------
def test_delete_modulus(client, auth):
    calc = _create(client, auth).json()
    assert client.delete(f"/calculations/{calc['id']}", headers=auth).status_code == 204
    assert _stored(calc["id"]) is None
