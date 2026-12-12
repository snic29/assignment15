from datetime import datetime, timezone
from uuid import uuid4
import pytest
import requests

# Import the Calculation model for direct model tests.
from app.models.calculation import Calculation

# ---------------------------------------------------------------------------
# Helper Fixtures and Functions
# ---------------------------------------------------------------------------
@pytest.fixture
def base_url(fastapi_server: str) -> str:
    """
    Returns the FastAPI server base URL without a trailing slash.
    """
    return fastapi_server.rstrip("/")

def _parse_datetime(dt_str: str) -> datetime:
    """Helper function to parse datetime strings from API responses."""
    if dt_str.endswith('Z'):
        dt_str = dt_str.replace('Z', '+00:00')
    return datetime.fromisoformat(dt_str)

def register_and_login(base_url: str, user_data: dict) -> dict:
    """
    Registers a new user and logs in, returning the token response data.
    """
    reg_url = f"{base_url}/users/register"
    login_url = f"{base_url}/users/login"
    
    reg_response = requests.post(reg_url, json=user_data)
    assert reg_response.status_code == 201, f"User registration failed: {reg_response.text}"
    
    login_payload = {
        "username": user_data["username"],
        "password": user_data["password"]
    }
    login_response = requests.post(login_url, json=login_payload)
    assert login_response.status_code == 200, f"Login failed: {login_response.text}"
    return login_response.json()

# ---------------------------------------------------------------------------
# Health and Auth Endpoint Tests
# ---------------------------------------------------------------------------
def test_health_endpoint(base_url: str):
    url = f"{base_url}/health"
    response = requests.get(url)
    assert response.status_code == 200, f"Expected status code 200 but got {response.status_code}. Response: {response.text}"
    assert response.json() == {"status": "ok"}, "Unexpected response from /health."

def test_user_registration(base_url: str):
    url = f"{base_url}/users/register"
    payload = {
        "first_name": "Alice",
        "last_name": "Smith",
        "email": "alice.smith@example.com",
        "username": "alicesmith",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    response = requests.post(url, json=payload)
    assert response.status_code == 201, f"Expected 201 but got {response.status_code}. Response: {response.text}"
    data = response.json()
    for key in ["id", "username", "email", "first_name", "last_name", "is_active", "is_verified"]:
        assert key in data, f"Field '{key}' missing in registration response."
    assert data["username"] == "alicesmith"
    assert data["email"] == "alice.smith@example.com"
    assert data["first_name"] == "Alice"
    assert data["last_name"] == "Smith"
    assert data["is_active"] is True
    assert data["is_verified"] is False

def test_user_login(base_url: str):
    reg_url = f"{base_url}/users/register"
    login_url = f"{base_url}/users/login"
    
    test_user = {
        "first_name": "Bob",
        "last_name": "Jones",
        "email": "bob.jones@example.com",
        "username": "bobjones",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    
    # Register user
    reg_response = requests.post(reg_url, json=test_user)
    assert reg_response.status_code == 201, f"User registration failed: {reg_response.text}"
    
    # Login user
    login_payload = {
        "username": test_user["username"],
        "password": test_user["password"]
    }
    login_response = requests.post(login_url, json=login_payload)
    assert login_response.status_code == 200, f"Login failed: {login_response.text}"
    
    login_data = login_response.json()
    required_fields = {
        "access_token": str,
        "refresh_token": str,
        "token_type": str,
        "expires_at": str,  # ISO datetime string
        "user_id": str,     # UUID string
        "username": str,
        "email": str,
        "first_name": str,
        "last_name": str,
        "is_active": bool,
        "is_verified": bool
    }
    
    for field, expected_type in required_fields.items():
        assert field in login_data, f"Missing field: {field}"
        assert isinstance(login_data[field], expected_type), f"Field {field} has wrong type. Expected {expected_type}, got {type(login_data[field])}"
    
    assert login_data["token_type"].lower() == "bearer", "Token type should be 'bearer'"
    assert len(login_data["access_token"]) > 0, "Access token should not be empty"
    assert len(login_data["refresh_token"]) > 0, "Refresh token should not be empty"
    assert login_data["username"] == test_user["username"]
    assert login_data["email"] == test_user["email"]
    assert login_data["first_name"] == test_user["first_name"]
    assert login_data["last_name"] == test_user["last_name"]
    assert login_data["is_active"] is True
    
    expires_at = _parse_datetime(login_data["expires_at"])
    current_time = datetime.now(timezone.utc)
    assert expires_at.tzinfo is not None, "expires_at should be timezone-aware"
    assert current_time.tzinfo is not None, "current_time should be timezone-aware"
    assert expires_at > current_time, "Token expiration should be in the future"

# ---------------------------------------------------------------------------
# Calculations Endpoints Integration Tests
# ---------------------------------------------------------------------------
# Note: All calculation creation requests now use the /calculations endpoint (not /calculations/add)
def test_create_calculation_addition(base_url: str):
    user_data = {
        "first_name": "Calc",
        "last_name": "Adder",
        "email": f"calc.adder{uuid4()}@example.com",
        "username": f"calc_adder_{uuid4()}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    token_data = register_and_login(base_url, user_data)
    access_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}/calculations"
    payload = {
        "type": "addition",
        "inputs": [10.5, 3, 2],
        "user_id": "ignored"
    }
    response = requests.post(url, json=payload, headers=headers)
    assert response.status_code == 201, f"Addition calculation creation failed: {response.text}"
    data = response.json()
    assert "result" in data and data["result"] == 15.5, f"Expected result 15.5, got {data.get('result')}"

def test_create_calculation_subtraction(base_url: str):
    user_data = {
        "first_name": "Calc",
        "last_name": "Subtractor",
        "email": f"calc.sub{uuid4()}@example.com",
        "username": f"calc_sub_{uuid4()}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    token_data = register_and_login(base_url, user_data)
    access_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}/calculations"
    payload = {
        "type": "subtraction",
        "inputs": [10, 3, 2],
        "user_id": "ignored"
    }
    response = requests.post(url, json=payload, headers=headers)
    assert response.status_code == 201, f"Subtraction calculation creation failed: {response.text}"
    data = response.json()
    # Expected result: 10 - 3 - 2 = 5
    assert "result" in data and data["result"] == 5, f"Expected result 5, got {data.get('result')}"

def test_create_calculation_multiplication(base_url: str):
    user_data = {
        "first_name": "Calc",
        "last_name": "Multiplier",
        "email": f"calc.mult{uuid4()}@example.com",
        "username": f"calc_mult_{uuid4()}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    token_data = register_and_login(base_url, user_data)
    access_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}/calculations"
    payload = {
        "type": "multiplication",
        "inputs": [2, 3, 4],
        "user_id": "ignored"
    }
    response = requests.post(url, json=payload, headers=headers)
    assert response.status_code == 201, f"Multiplication calculation creation failed: {response.text}"
    data = response.json()
    # Expected result: 2 * 3 * 4 = 24
    assert "result" in data and data["result"] == 24, f"Expected result 24, got {data.get('result')}"

def test_create_calculation_division(base_url: str):
    user_data = {
        "first_name": "Calc",
        "last_name": "Divider",
        "email": f"calc.div{uuid4()}@example.com",
        "username": f"calc_div_{uuid4()}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    token_data = register_and_login(base_url, user_data)
    access_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}/calculations"
    payload = {
        "type": "division",
        "inputs": [100, 2, 5],
        "user_id": "ignored"
    }
    response = requests.post(url, json=payload, headers=headers)
    assert response.status_code == 201, f"Division calculation creation failed: {response.text}"
    data = response.json()
    # Expected result: 100 / 2 / 5 = 10
    assert "result" in data and data["result"] == 10, f"Expected result 10, got {data.get('result')}"

def test_list_get_update_delete_calculation(base_url: str):
    user_data = {
        "first_name": "Calc",
        "last_name": "CRUD",
        "email": f"calc.crud{uuid4()}@example.com",
        "username": f"calc_crud_{uuid4()}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!"
    }
    token_data = register_and_login(base_url, user_data)
    access_token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    
    # Create a calculation (e.g., multiplication)
    create_url = f"{base_url}/calculations"
    payload = {
        "type": "multiplication",
        "inputs": [3, 4],
        "user_id": "ignored"
    }
    create_response = requests.post(create_url, json=payload, headers=headers)
    assert create_response.status_code == 201, f"Calculation creation failed: {create_response.text}"
    calc = create_response.json()
    calc_id = calc["id"]
    
    # List calculations
    list_url = f"{base_url}/calculations"
    list_response = requests.get(list_url, headers=headers)
    assert list_response.status_code == 200, f"List calculations failed: {list_response.text}"
    calc_list = list_response.json()
    assert any(c["id"] == calc_id for c in calc_list), "Created calculation not found in list"
    
    # Get calculation by ID
    get_url = f"{base_url}/calculations/{calc_id}"
    get_response = requests.get(get_url, headers=headers)
    assert get_response.status_code == 200, f"Get calculation failed: {get_response.text}"
    get_calc = get_response.json()
    assert get_calc["id"] == calc_id, "Mismatch in calculation id"
    
    # Update calculation: PUT replaces type and inputs (both required)
    update_url = f"{base_url}/calculations/{calc_id}"
    update_payload = {"type": "multiplication", "inputs": [5, 6]}
    update_response = requests.put(update_url, json=update_payload, headers=headers)
    assert update_response.status_code == 200, f"Update calculation failed: {update_response.text}"
    updated_calc = update_response.json()
    # For multiplication, expected result = 5 * 6 = 30
    expected_result = 30
    assert updated_calc["result"] == expected_result, f"Expected updated result {expected_result}, got {updated_calc['result']}"
    
    # Delete calculation
    delete_url = f"{base_url}/calculations/{calc_id}"
    delete_response = requests.delete(delete_url, headers=headers)
    assert delete_response.status_code == 204, f"Delete calculation failed: {delete_response.text}"
    
    # Verify deletion: GET should return 404
    get_response_after_delete = requests.get(get_url, headers=headers)
    assert get_response_after_delete.status_code == 404, "Expected 404 after deletion"

# ---------------------------------------------------------------------------
# Direct Model Tests for Calculation Operations
# ---------------------------------------------------------------------------
def test_model_addition():
    dummy_user_id = uuid4()
    calc = Calculation.create("addition", dummy_user_id, [1, 2, 3])
    result = calc.get_result()
    assert result == 6, f"Addition result incorrect: expected 6, got {result}"

def test_model_subtraction():
    dummy_user_id = uuid4()
    calc = Calculation.create("subtraction", dummy_user_id, [10, 3, 2])
    result = calc.get_result()
    assert result == 5, f"Subtraction result incorrect: expected 5, got {result}"

def test_model_multiplication():
    dummy_user_id = uuid4()
    calc = Calculation.create("multiplication", dummy_user_id, [2, 3, 4])
    result = calc.get_result()
    assert result == 24, f"Multiplication result incorrect: expected 24, got {result}"

def test_model_division():
    dummy_user_id = uuid4()
    calc = Calculation.create("division", dummy_user_id, [100, 2, 5])
    result = calc.get_result()
    assert result == 10, f"Division result incorrect: expected 10, got {result}"
    
    # Test division by zero error
    with pytest.raises(ValueError):
        calc_zero = Calculation.create("division", dummy_user_id, [100, 0])
        calc_zero.get_result()


# ---------------------------------------------------------------------------
# Additional BREAD API Tests (positive and negative)
# ---------------------------------------------------------------------------
def _new_user_headers(base_url: str) -> dict:
    """Register a fresh user, log in, and return Authorization headers."""
    suffix = uuid4().hex[:12]
    user_data = {
        "first_name": "Bread",
        "last_name": "Tester",
        "email": f"bread.{suffix}@example.com",
        "username": f"bread_{suffix}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!",
    }
    token = register_and_login(base_url, user_data)["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers(base_url: str) -> dict:
    return _new_user_headers(base_url)


@pytest.fixture
def created_calc(base_url: str, auth_headers: dict) -> dict:
    response = requests.post(
        f"{base_url}/calculations",
        json={"type": "division", "inputs": [100, 4]},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_patch_updates_inputs_and_result(base_url, auth_headers, created_calc):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json={"inputs": [90, 3]}, headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["inputs"] == [90, 3]
    assert data["result"] == 30
    assert data["type"] == "division"


def test_browse_lists_only_own_calculations_newest_first(base_url, auth_headers):
    ids = []
    for inputs in ([1, 2], [3, 4], [5, 6]):
        r = requests.post(f"{base_url}/calculations",
                          json={"type": "addition", "inputs": inputs}, headers=auth_headers)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])

    # Another user's calculation must not appear in this user's list.
    other_headers = _new_user_headers(base_url)
    requests.post(f"{base_url}/calculations",
                  json={"type": "addition", "inputs": [7, 8]}, headers=other_headers)

    response = requests.get(f"{base_url}/calculations", headers=auth_headers)
    assert response.status_code == 200
    assert [c["id"] for c in response.json()] == list(reversed(ids))


@pytest.mark.parametrize("method, path, body", [
    ("get", "/calculations", None),
    ("post", "/calculations", {"type": "addition", "inputs": [1, 2]}),
    ("get", f"/calculations/{uuid4()}", None),
    ("put", f"/calculations/{uuid4()}", {"type": "addition", "inputs": [1, 2]}),
    ("patch", f"/calculations/{uuid4()}", {"inputs": [1, 2]}),
    ("delete", f"/calculations/{uuid4()}", None),
])
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-real-token"}],
                         ids=["no-token", "bad-token"])
def test_calculation_endpoints_require_auth(base_url, method, path, body, headers):
    response = requests.request(method, f"{base_url}{path}", json=body, headers=headers)
    assert response.status_code == 401, response.text


@pytest.mark.parametrize("payload", [
    {"type": "square_root", "inputs": [1, 2]},          # unsupported operation
    {"type": "addition", "inputs": [1]},            # too few inputs
    {"type": "addition", "inputs": ["a", "b"]},     # non-numeric inputs
    {"type": "addition", "inputs": "1,2"},          # inputs not a list
    {"type": "division", "inputs": [10, 0]},        # division by zero
    {"inputs": [1, 2]},                             # missing type
], ids=["bad-type", "one-input", "non-numeric", "not-a-list", "divide-by-zero", "missing-type"])
def test_create_calculation_invalid_input(base_url, auth_headers, payload):
    response = requests.post(f"{base_url}/calculations", json=payload, headers=auth_headers)
    assert response.status_code == 422, response.text


# A body that is valid for both PUT (needs type and inputs) and PATCH.
VALID_UPDATE = {"type": "addition", "inputs": [1, 2]}


def _get(base_url, headers, calc_id) -> dict:
    r = requests.get(f"{base_url}/calculations/{calc_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_put_replaces_type_and_inputs(base_url, auth_headers, created_calc):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.put(url, json={"type": "Subtraction", "inputs": [10, 4]}, headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["type"] == "subtraction"      # type normalised to lowercase
    assert data["inputs"] == [10, 4]
    assert data["result"] == 6
    assert data["id"] == created_calc["id"]
    assert data["created_at"] == created_calc["created_at"]
    assert _parse_datetime(data["updated_at"]) >= _parse_datetime(created_calc["updated_at"])
    # The change is stored, and the row now loads as the new type.
    assert _get(base_url, auth_headers, created_calc["id"]) == data


@pytest.mark.parametrize("body", [
    {"inputs": [1, 2]},                 # missing type
    {"type": "addition"},               # missing inputs
    {},                                 # missing both
    {"type": "square_root", "inputs": [1, 2]},
    {"type": "addition", "inputs": [5]},
    {"type": "addition", "inputs": ["x", 1]},
    {"type": "division", "inputs": [10, 0]},
], ids=["no-type", "no-inputs", "empty", "bad-type", "one-input", "non-numeric", "divide-by-zero"])
def test_put_invalid_body_returns_422(base_url, auth_headers, created_calc, body):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.put(url, json=body, headers=auth_headers)
    assert response.status_code == 422, response.text
    assert _get(base_url, auth_headers, created_calc["id"])["inputs"] == [100, 4]


def test_patch_changes_only_type(base_url, auth_headers, created_calc):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json={"type": "multiplication"}, headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["type"] == "multiplication"
    assert data["inputs"] == [100, 4]          # kept
    assert data["result"] == 400
    assert _get(base_url, auth_headers, created_calc["id"]) == data


def test_patch_with_both_fields(base_url, auth_headers, created_calc):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json={"type": "addition", "inputs": [1, 2, 3]},
                              headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["type"] == "addition"
    assert response.json()["result"] == 6


def test_patch_empty_body_keeps_calculation(base_url, auth_headers, created_calc):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json={}, headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["type"], data["inputs"], data["result"]) == ("division", [100, 4], 25)


@pytest.mark.parametrize("body", [
    {"type": "square_root"},
    {"type": 5},
    {"inputs": [5]},
    {"inputs": ["x", 1]},
    {"inputs": "1,2"},
], ids=["bad-type", "non-string-type", "one-input", "non-numeric", "not-a-list"])
def test_patch_invalid_body_returns_422(base_url, auth_headers, created_calc, body):
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json=body, headers=auth_headers)
    assert response.status_code == 422, response.text
    assert _get(base_url, auth_headers, created_calc["id"])["inputs"] == [100, 4]


def test_patch_inputs_dividing_by_zero_returns_400(base_url, auth_headers, created_calc):
    """The stored type is division, so new inputs with a zero divisor are rejected."""
    url = f"{base_url}/calculations/{created_calc['id']}"
    response = requests.patch(url, json={"inputs": [10, 0]}, headers=auth_headers)
    assert response.status_code == 400, response.text
    assert "zero" in response.json()["detail"].lower()

    unchanged = _get(base_url, auth_headers, created_calc["id"])
    assert (unchanged["inputs"], unchanged["result"]) == ([100, 4], 25)


def test_patch_type_to_division_with_zero_divisor_returns_400(base_url, auth_headers):
    """Changing only the type can make the stored inputs divide by zero."""
    r = requests.post(f"{base_url}/calculations",
                      json={"type": "addition", "inputs": [5, 0]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    calc = r.json()

    response = requests.patch(f"{base_url}/calculations/{calc['id']}",
                              json={"type": "division"}, headers=auth_headers)
    assert response.status_code == 400, response.text

    unchanged = _get(base_url, auth_headers, calc["id"])
    assert (unchanged["type"], unchanged["result"]) == ("addition", 5)


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
def test_malformed_calculation_id_returns_400(base_url, auth_headers, method):
    body = VALID_UPDATE if method in ("put", "patch") else None
    response = requests.request(method, f"{base_url}/calculations/not-a-uuid",
                                json=body, headers=auth_headers)
    assert response.status_code == 400, response.text


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
def test_missing_calculation_returns_404(base_url, auth_headers, method):
    body = VALID_UPDATE if method in ("put", "patch") else None
    response = requests.request(method, f"{base_url}/calculations/{uuid4()}",
                                json=body, headers=auth_headers)
    assert response.status_code == 404, response.text


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
def test_cannot_access_other_users_calculation(base_url, created_calc, auth_headers, method):
    other_headers = _new_user_headers(base_url)
    url = f"{base_url}/calculations/{created_calc['id']}"
    body = VALID_UPDATE if method in ("put", "patch") else None
    response = requests.request(method, url, json=body, headers=other_headers)
    assert response.status_code == 404, response.text

    # The owner still sees the original, untouched calculation.
    owner_view = requests.get(url, headers=auth_headers)
    assert owner_view.status_code == 200
    assert owner_view.json()["inputs"] == [100, 4]


# ---------------------------------------------------------------------------
# /users routes and the old /auth aliases
# ---------------------------------------------------------------------------
def test_users_me_returns_current_user(base_url):
    suffix = uuid4().hex[:12]
    user_data = {
        "first_name": "Me",
        "last_name": "Myself",
        "email": f"me.{suffix}@example.com",
        "username": f"me_{suffix}",
        "password": "SecurePass123!",
        "confirm_password": "SecurePass123!",
    }
    token = register_and_login(base_url, user_data)["access_token"]
    response = requests.get(f"{base_url}/users/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["username"] == user_data["username"]
    assert data["email"] == user_data["email"]
    assert "password" not in data


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-real-token"}],
                         ids=["no-token", "bad-token"])
def test_users_me_requires_auth(base_url, headers):
    assert requests.get(f"{base_url}/users/me", headers=headers).status_code == 401


def test_users_token_form_login(base_url):
    suffix = uuid4().hex[:12]
    user_data = {
        "first_name": "Form", "last_name": "Login",
        "email": f"form.{suffix}@example.com", "username": f"form_{suffix}",
        "password": "SecurePass123!", "confirm_password": "SecurePass123!",
    }
    register_and_login(base_url, user_data)
    ok = requests.post(f"{base_url}/users/token",
                       data={"username": user_data["username"], "password": user_data["password"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["token_type"] == "bearer"

    bad = requests.post(f"{base_url}/users/token",
                        data={"username": user_data["username"], "password": "WrongPass123!"})
    assert bad.status_code == 401


def test_users_login_wrong_password_returns_401(base_url):
    response = requests.post(f"{base_url}/users/login",
                             json={"username": f"nobody_{uuid4().hex[:8]}", "password": "WrongPass123!"})
    assert response.status_code == 401


def test_legacy_auth_routes_still_work(base_url):
    """/auth/* stay as hidden aliases of /users/* for older clients."""
    suffix = uuid4().hex[:12]
    user_data = {
        "first_name": "Legacy", "last_name": "Client",
        "email": f"legacy.{suffix}@example.com", "username": f"legacy_{suffix}",
        "password": "SecurePass123!", "confirm_password": "SecurePass123!",
    }
    assert requests.post(f"{base_url}/auth/register", json=user_data).status_code == 201
    login = requests.post(f"{base_url}/auth/login",
                          json={"username": user_data["username"], "password": user_data["password"]})
    assert login.status_code == 200, login.text
    token = requests.post(f"{base_url}/auth/token",
                          data={"username": user_data["username"], "password": user_data["password"]})
    assert token.status_code == 200, token.text

    # Hidden from the OpenAPI docs, while the /users routes are listed.
    paths = requests.get(f"{base_url}/openapi.json").json()["paths"]
    assert "/users/login" in paths and "/users/register" in paths and "/users/me" in paths
    assert not any(p.startswith("/auth/") for p in paths)
