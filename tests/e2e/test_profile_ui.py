"""
Playwright end-to-end tests for the profile page (/profile).

The main flow goes through the real UI from start to finish:
login form -> header "Profile" link -> change password -> signed out -> log in again.
Other tests cover editing username/email and the error cases, both those caught
in the browser (nothing is sent) and those the server rejects.
"""
from uuid import uuid4

import pytest
import requests
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

PASSWORD = "SecurePass123!"
NEW_PASSWORD = "Changed456@pw"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@pytest.fixture
def base_url(fastapi_server: str) -> str:
    return fastapi_server.rstrip("/")


def _new_user_data(prefix: str = "prof") -> dict:
    suffix = uuid4().hex[:10]
    return {
        "first_name": "Profile",
        "last_name": "Tester",
        "email": f"{prefix}.{suffix}@example.com",
        "username": f"{prefix}_{suffix}",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }


def _register(base_url: str, prefix: str = "prof") -> dict:
    user = _new_user_data(prefix)
    r = requests.post(f"{base_url}/users/register", json=user)
    assert r.status_code == 201, r.text
    return user


def _api_login(base_url: str, username: str, password: str) -> requests.Response:
    return requests.post(f"{base_url}/users/login",
                         json={"username": username, "password": password})


def _login_through_form(page: Page, base_url: str, username: str, password: str) -> None:
    page.goto(f"{base_url}/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("button[type=submit]")


def _sign_in(page: Page, base_url: str, user: dict) -> None:
    """Store a token the way the login page does, then open the profile page."""
    tokens = _api_login(base_url, user["username"], user["password"]).json()
    page.goto(f"{base_url}/login")
    page.evaluate(
        """([token, username]) => {
            localStorage.setItem('access_token', token);
            localStorage.setItem('username', username);
        }""",
        [tokens["access_token"], user["username"]],
    )
    page.goto(f"{base_url}/profile")
    # The form is filled once GET /users/me has answered.
    expect(page.locator("#profileUsername")).to_have_value(user["username"])


def _track(page: Page, method: str, path: str) -> list:
    """Record every `method` request the page sends to a URL ending in `path`."""
    sent = []
    page.on("request", lambda req: sent.append(req)
            if req.method == method and req.url.endswith(path) else None)
    return sent


def _fill_password_form(page: Page, current: str, new: str, confirm: str = None) -> None:
    page.fill("#currentPassword", current)
    page.fill("#newPassword", new)
    page.fill("#confirmNewPassword", new if confirm is None else confirm)


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------
def test_login_profile_change_password_and_relogin(page: Page, base_url: str):
    """The whole flow through the UI: login -> profile -> password change -> re-login."""
    user = _register(base_url, "flow")

    # 1. Log in with the form.
    _login_through_form(page, base_url, user["username"], PASSWORD)
    page.wait_for_url(f"{base_url}/dashboard", timeout=5000)

    # 2. Open the profile from the header link; it shows the current details.
    page.click("#layoutProfileLink")
    page.wait_for_url(f"{base_url}/profile")
    expect(page.locator("#profileUsername")).to_have_value(user["username"])
    expect(page.locator("#profileEmail")).to_have_value(user["email"])

    # 3. Change the password.
    _fill_password_form(page, PASSWORD, NEW_PASSWORD)
    with page.expect_response("**/users/me/password") as response_info:
        page.click("#changePasswordBtn")
    assert response_info.value.status == 200
    expect(page.locator("#passwordSuccessMessage")).to_contain_text("Password changed")

    # 4. The page signs the user out and sends them to the login page.
    page.wait_for_url(f"{base_url}/login", timeout=5000)
    assert page.evaluate("() => localStorage.getItem('access_token')") is None

    # 5. The old password no longer works...
    page.fill("#username", user["username"])
    page.fill("#password", PASSWORD)
    with page.expect_response("**/users/login") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 401
    expect(page.locator("#errorMessage")).to_have_text("Invalid username or password")

    # 6. ...and the new one does.
    page.fill("#password", NEW_PASSWORD)
    with page.expect_response("**/users/login") as response_info:
        page.click("button[type=submit]")
    assert response_info.value.status == 200
    page.wait_for_url(f"{base_url}/dashboard", timeout=5000)
    assert page.evaluate("() => localStorage.getItem('access_token')")


def test_update_username_and_email(page: Page, base_url: str):
    user = _register(base_url, "edit")
    _sign_in(page, base_url, user)
    new = _new_user_data("renamed")

    page.fill("#profileUsername", new["username"])
    page.fill("#profileEmail", new["email"])
    page.fill("#profileFirstName", "Grace")
    with page.expect_response(lambda r: r.url.endswith("/users/me")
                              and r.request.method == "PATCH") as response_info:
        page.click("#saveProfileBtn")
    response = response_info.value
    assert response.status == 200
    # Only the changed fields were sent.
    assert response.request.post_data_json == {
        "username": new["username"], "email": new["email"], "first_name": "Grace",
    }

    expect(page.locator("#profileSuccessMessage")).to_have_text("Profile updated successfully.")
    expect(page.locator("#layoutUserWelcome")).to_have_text(f"Welcome, {new['username']}!")
    assert page.evaluate("() => localStorage.getItem('username')") == new["username"]

    # The change was stored: a reload shows it, and the new username logs in.
    page.reload()
    expect(page.locator("#profileUsername")).to_have_value(new["username"])
    expect(page.locator("#profileEmail")).to_have_value(new["email"])
    expect(page.locator("#profileFirstName")).to_have_value("Grace")
    assert _api_login(base_url, new["username"], PASSWORD).status_code == 200
    assert _api_login(base_url, user["username"], PASSWORD).status_code == 401


# ---------------------------------------------------------------------------
# Negative: rejected by the server
# ---------------------------------------------------------------------------
def test_wrong_current_password_shows_error(page: Page, base_url: str):
    user = _register(base_url, "wrongcur")
    _sign_in(page, base_url, user)

    _fill_password_form(page, "NotMyPass123!", NEW_PASSWORD)
    with page.expect_response("**/users/me/password") as response_info:
        page.click("#changePasswordBtn")
    assert response_info.value.status == 400

    expect(page.locator("#passwordErrorMessage")).to_have_text("Current password is incorrect")
    expect(page.locator("#passwordSuccess")).to_be_hidden()
    # Still signed in, still on the page, and the old password still works.
    assert page.url == f"{base_url}/profile"
    assert page.evaluate("() => localStorage.getItem('access_token')")
    assert _api_login(base_url, user["username"], PASSWORD).status_code == 200


def test_duplicate_username_shows_error(page: Page, base_url: str):
    other = _register(base_url, "taken")
    user = _register(base_url, "dupe")
    _sign_in(page, base_url, user)

    page.fill("#profileUsername", other["username"])
    with page.expect_response(lambda r: r.url.endswith("/users/me")
                              and r.request.method == "PATCH") as response_info:
        page.click("#saveProfileBtn")
    assert response_info.value.status == 400
    expect(page.locator("#profileErrorMessage")).to_have_text("Username already taken")
    expect(page.locator("#profileSuccess")).to_be_hidden()


def test_duplicate_email_shows_error(page: Page, base_url: str):
    other = _register(base_url, "takenmail")
    user = _register(base_url, "dupemail")
    _sign_in(page, base_url, user)

    page.fill("#profileEmail", other["email"])
    with page.expect_response(lambda r: r.url.endswith("/users/me")
                              and r.request.method == "PATCH") as response_info:
        page.click("#saveProfileBtn")
    assert response_info.value.status == 400
    expect(page.locator("#profileErrorMessage")).to_have_text("Email already registered")


# ---------------------------------------------------------------------------
# Negative: caught in the browser, nothing sent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "current, new, confirm, message",
    [
        (PASSWORD, NEW_PASSWORD, "Different789#", "New passwords do not match."),
        (PASSWORD, "Ab1!", "Ab1!", "at least 8 characters"),
        (PASSWORD, "alllower123!", "alllower123!", "uppercase letter"),
        (PASSWORD, "NoSpecial123", "NoSpecial123", "special character"),
        (PASSWORD, PASSWORD, PASSWORD, "must be different"),
        ("", NEW_PASSWORD, NEW_PASSWORD, "enter your current password"),
        ("short", NEW_PASSWORD, NEW_PASSWORD, "Current password is incorrect."),
    ],
    ids=["mismatch", "too-short", "no-uppercase", "no-special", "same-as-current", "no-current",
         "short-current"],
)
def test_invalid_password_change_is_blocked_in_browser(
    page: Page, base_url: str, current, new, confirm, message
):
    user = _register(base_url, "pwval")
    _sign_in(page, base_url, user)
    sent = _track(page, "POST", "/users/me/password")

    _fill_password_form(page, current, new, confirm)
    page.click("#changePasswordBtn")

    expect(page.locator("#passwordErrorMessage")).to_contain_text(message)
    assert sent == []
    assert _api_login(base_url, user["username"], PASSWORD).status_code == 200


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("#profileEmail", "not-an-email", "valid email"),
        ("#profileUsername", "ab", "between 3 and 50"),
        ("#profileFirstName", "   ", "First name"),
    ],
    ids=["bad-email", "short-username", "blank-first-name"],
)
def test_invalid_profile_is_blocked_in_browser(page: Page, base_url: str, field, value, message):
    user = _register(base_url, "profval")
    _sign_in(page, base_url, user)
    sent = _track(page, "PATCH", "/users/me")

    page.fill(field, value)
    page.click("#saveProfileBtn")

    expect(page.locator("#profileErrorMessage")).to_contain_text(message)
    assert sent == []


def test_saving_without_changes_sends_nothing(page: Page, base_url: str):
    user = _register(base_url, "nochange")
    _sign_in(page, base_url, user)
    sent = _track(page, "PATCH", "/users/me")

    page.click("#saveProfileBtn")

    expect(page.locator("#profileErrorMessage")).to_have_text("No changes to save.")
    assert sent == []


# ---------------------------------------------------------------------------
# Negative: not signed in
# ---------------------------------------------------------------------------
def test_profile_without_token_redirects_to_login(page: Page, base_url: str):
    page.goto(f"{base_url}/profile")
    page.wait_for_url(f"{base_url}/login", timeout=5000)


def test_profile_with_invalid_token_redirects_to_login(page: Page, base_url: str):
    page.goto(f"{base_url}/login")
    page.evaluate("() => localStorage.setItem('access_token', 'not-a-real-token')")
    page.goto(f"{base_url}/profile")
    page.wait_for_url(f"{base_url}/login", timeout=5000)
    assert page.evaluate("() => localStorage.getItem('access_token')") is None


def test_password_change_signs_out_other_sessions(page: Page, base_url: str):
    """A token from before the password change (another device) stops working."""
    user = _register(base_url, "revoke")
    _sign_in(page, base_url, user)  # this browser's session predates the change

    # The password is changed from somewhere else (here: directly through the API).
    other = _api_login(base_url, user["username"], PASSWORD).json()
    r = requests.post(
        f"{base_url}/users/me/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD,
              "confirm_new_password": NEW_PASSWORD},
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert r.status_code == 200, r.text

    # The next page this browser opens gets 401 and is sent back to the login page.
    page.goto(f"{base_url}/dashboard")
    page.wait_for_url(f"{base_url}/login", timeout=5000)


def test_profile_link_hidden_when_logged_out(page: Page, base_url: str):
    page.goto(f"{base_url}/login")
    expect(page.locator("#layoutProfileLink")).to_be_hidden()
