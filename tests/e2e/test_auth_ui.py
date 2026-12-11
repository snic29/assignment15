"""
Playwright end-to-end tests for the register and login pages.

Each test drives a real Chromium browser against the uvicorn server started by
the `fastapi_server` fixture: it finds the form fields, types valid or invalid
data, submits, and checks the resulting UI state (and, where relevant, the HTTP
response the page received).
"""
import uuid

import pytest
import requests
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

VALID_PASSWORD = "SecurePass123!"


@pytest.fixture
def base_url(fastapi_server: str) -> str:
    return fastapi_server.rstrip("/")


def _unique_user(prefix: str = "ui") -> dict:
    suffix = uuid.uuid4().hex[:8]
    return {
        "username": f"{prefix}{suffix}",
        "email": f"{prefix}{suffix}@example.com",
        "first_name": "Test",
        "last_name": "User",
        "password": VALID_PASSWORD,
        "confirm_password": VALID_PASSWORD,
    }


def _register_via_api(base_url: str, user: dict) -> None:
    response = requests.post(f"{base_url}/users/register", json=user)
    assert response.status_code == 201, response.text


def _track_requests(page: Page, path: str) -> list:
    """Record every request the page sends to `path`."""
    sent = []
    page.on("request", lambda req: sent.append(req) if req.url.endswith(path) else None)
    return sent


def _validation_message(page: Page, selector: str) -> str:
    """The browser's built-in validation message for a field ('' if it is valid)."""
    return page.eval_on_selector(selector, "el => el.validationMessage")


def _fill_registration_form(page: Page, user: dict) -> None:
    page.fill("#username", user["username"])
    page.fill("#email", user["email"])
    page.fill("#first_name", user["first_name"])
    page.fill("#last_name", user["last_name"])
    page.fill("#password", user["password"])
    page.fill("#confirm_password", user["confirm_password"])


# --------------------------------------------------------------------------
# Positive
# --------------------------------------------------------------------------
def test_register_with_valid_data_shows_success(page: Page, base_url: str):
    user = _unique_user("reg")
    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)

    with page.expect_response("**/users/register") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 201

    expect(page.locator("#successAlert")).to_be_visible()
    expect(page.locator("#successMessage")).to_contain_text("Registration successful")
    expect(page.locator("#errorAlert")).to_be_hidden()

    # The page sends the user on to the login form.
    page.wait_for_url(f"{base_url}/login", timeout=5000)


def test_login_with_correct_credentials_stores_token(page: Page, base_url: str):
    user = _unique_user("login")
    _register_via_api(base_url, user)

    page.goto(f"{base_url}/login")
    page.fill("#username", user["email"])
    page.fill("#password", user["password"])

    with page.expect_response("**/users/login") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 200

    expect(page.locator("#successAlert")).to_be_visible()
    expect(page.locator("#successMessage")).to_contain_text("Login successful")

    token = page.evaluate("() => localStorage.getItem('access_token')")
    assert token, "access_token was not stored in localStorage"
    assert token.count(".") == 2, "stored token does not look like a JWT"
    assert page.evaluate("() => localStorage.getItem('username')") == user["username"]

    # With a stored token the user lands on the dashboard.
    page.wait_for_url(f"{base_url}/dashboard", timeout=5000)


def test_registered_user_can_log_in_through_the_ui(page: Page, base_url: str):
    """Full flow: register in the UI, get redirected, log in with the same details."""
    user = _unique_user("flow")
    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)
    page.click("button[type=submit]")
    page.wait_for_url(f"{base_url}/login", timeout=5000)

    page.fill("#username", user["email"])
    page.fill("#password", user["password"])
    page.click("button[type=submit]")

    expect(page.locator("#successMessage")).to_contain_text("Login successful")
    assert page.evaluate("() => localStorage.getItem('access_token')")


# --------------------------------------------------------------------------
# Negative
# --------------------------------------------------------------------------
def test_register_with_short_password_shows_error(page: Page, base_url: str):
    user = _unique_user("short")
    user["password"] = user["confirm_password"] = "Ab1!"
    register_requests = _track_requests(page, "/users/register")

    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)
    page.click("button[type=submit]")

    # The password field has minlength="8", so the browser blocks the submit
    # and shows its own validation message on the field.
    assert page.eval_on_selector("#password", "el => el.validity.tooShort")
    assert "8 characters" in _validation_message(page, "#password")
    expect(page.locator("#successAlert")).to_be_hidden()
    # Caught on the front end: nothing was sent to the server.
    assert register_requests == []
    assert page.url == f"{base_url}/register"


def test_register_with_invalid_email_shows_error(page: Page, base_url: str):
    user = _unique_user("bademail")
    user["email"] = "not-an-email"
    register_requests = _track_requests(page, "/users/register")

    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)
    page.click("button[type=submit]")

    # type="email" makes the browser reject the value and show its own message.
    assert page.eval_on_selector("#email", "el => el.validity.typeMismatch")
    assert "@" in _validation_message(page, "#email")
    expect(page.locator("#successAlert")).to_be_hidden()
    assert register_requests == []


def test_register_with_mismatched_passwords_shows_error(page: Page, base_url: str):
    user = _unique_user("mismatch")
    user["confirm_password"] = "DifferentPass123!"

    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)
    page.click("button[type=submit]")

    expect(page.locator("#errorMessage")).to_have_text("Passwords do not match")


def test_register_duplicate_email_shows_server_error(page: Page, base_url: str):
    user = _unique_user("dupe")
    _register_via_api(base_url, user)

    page.goto(f"{base_url}/register")
    _fill_registration_form(page, user)
    with page.expect_response("**/users/register") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 400

    expect(page.locator("#errorAlert")).to_be_visible()
    expect(page.locator("#errorMessage")).to_contain_text("already exists")
    expect(page.locator("#successAlert")).to_be_hidden()


def test_login_with_wrong_password_shows_invalid_credentials(page: Page, base_url: str):
    user = _unique_user("wrongpw")
    _register_via_api(base_url, user)

    page.goto(f"{base_url}/login")
    page.fill("#username", user["email"])
    page.fill("#password", "WrongPass123!")

    with page.expect_response("**/users/login") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 401

    expect(page.locator("#errorAlert")).to_be_visible()
    expect(page.locator("#errorMessage")).to_have_text("Invalid username or password")
    expect(page.locator("#successAlert")).to_be_hidden()
    assert page.evaluate("() => localStorage.getItem('access_token')") is None
    assert page.url == f"{base_url}/login"


def test_login_with_empty_fields_shows_error(page: Page, base_url: str):
    login_requests = _track_requests(page, "/users/login")

    page.goto(f"{base_url}/login")
    page.click("button[type=submit]")

    # Both fields are `required`, so the browser blocks the submit and flags
    # the first empty field.
    assert page.eval_on_selector("#username", "el => el.validity.valueMissing")
    assert _validation_message(page, "#username") != ""
    expect(page.locator("#successAlert")).to_be_hidden()
    assert login_requests == []
