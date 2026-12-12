"""
Playwright tests for the exponentiation operation in the calculation pages:
adding it from the dashboard, seeing it on the view page, editing it with the
live preview, and the inputs the browser rejects before anything is sent.
"""
import re
from uuid import uuid4

import pytest
import requests
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

PASSWORD = "SecurePass123!"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@pytest.fixture
def base_url(fastapi_server: str) -> str:
    return fastapi_server.rstrip("/")


@pytest.fixture
def user(base_url: str) -> dict:
    """A registered, logged-in user: the login response."""
    suffix = uuid4().hex[:12]
    data = {
        "first_name": "Pow", "last_name": "Tester",
        "email": f"pow.{suffix}@example.com", "username": f"pow_{suffix}",
        "password": PASSWORD, "confirm_password": PASSWORD,
    }
    assert requests.post(f"{base_url}/users/register", json=data).status_code == 201
    r = requests.post(f"{base_url}/users/login",
                      json={"username": data["username"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def _headers(user: dict) -> dict:
    return {"Authorization": f"Bearer {user['access_token']}"}


def _create_calc(base_url: str, user: dict, calc_type: str, inputs: list) -> dict:
    r = requests.post(f"{base_url}/calculations",
                      json={"type": calc_type, "inputs": inputs}, headers=_headers(user))
    assert r.status_code == 201, r.text
    return r.json()


def _list_calcs(base_url: str, user: dict) -> list:
    return requests.get(f"{base_url}/calculations", headers=_headers(user)).json()


def _sign_in(page: Page, base_url: str, user: dict) -> None:
    page.goto(f"{base_url}/login")
    page.evaluate(
        """([token, username]) => {
            localStorage.setItem('access_token', token);
            localStorage.setItem('username', username);
        }""",
        [user["access_token"], user["username"]],
    )


def _open_dashboard(page: Page, base_url: str, user: dict) -> None:
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    expect(page.locator("#calculationsTable")).not_to_contain_text("Loading")


def _row(page: Page, calc_id: str):
    return page.locator(f'tr.calc-row[data-calc-id="{calc_id}"]')


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------
def test_exponentiation_is_offered_with_its_own_hint(page: Page, base_url: str, user: dict):
    _open_dashboard(page, base_url, user)
    expect(page.locator("#calcType option[value=exponentiation]")).to_have_count(1)
    expect(page.locator("#calcInputsHint")).to_have_text("At least two numbers.")

    page.select_option("#calcType", "exponentiation")
    expect(page.locator("#calcInputsHint")).to_have_text(
        "Exactly two numbers: a base and an exponent.")
    expect(page.locator("#calcInputs")).to_have_attribute("placeholder", "e.g. 2, 10")

    page.select_option("#calcType", "addition")
    expect(page.locator("#calcInputsHint")).to_have_text("At least two numbers.")


@pytest.mark.parametrize("inputs, expected", [
    ("2, 10", "1024"),
    ("9, 0.5", "3"),
    ("2, -2", "0.25"),
    ("-3, 3", "-27"),
])
def test_add_exponentiation_from_dashboard(page: Page, base_url: str, user: dict,
                                           inputs, expected):
    _open_dashboard(page, base_url, user)
    page.select_option("#calcType", "exponentiation")
    page.fill("#calcInputs", inputs)
    with page.expect_response(lambda r: r.url.endswith("/calculations")
                              and r.request.method == "POST") as response_info:
        page.click('#calculationForm button[type="submit"]')
    assert response_info.value.status == 201

    expect(page.locator("#successMessage")).to_have_text(f"Calculation complete: {expected}")
    calcs = _list_calcs(base_url, user)
    assert len(calcs) == 1 and calcs[0]["type"] == "exponentiation"
    row = _row(page, calcs[0]["id"])
    expect(row.locator(".calc-result")).to_have_text(expected)
    expect(row).to_contain_text("exponentiation")
    # After the form resets to addition, the hint follows.
    expect(page.locator("#calcInputsHint")).to_have_text("At least two numbers.")


def test_view_page_shows_power(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "exponentiation", [3, 4])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/view/{calc['id']}")

    details = page.locator("#calcDetails")
    expect(details).to_contain_text("exponentiation")
    expect(details).to_contain_text("81")
    visual = page.locator("#calculationVisual")
    expect(visual).to_contain_text("exponentiation Operation")
    expect(visual).to_contain_text(re.compile(r"3\s*\^\s*4"))
    expect(visual).to_contain_text("81")


def test_edit_exponentiation_with_live_preview(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "exponentiation", [2, 3])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")

    expect(page.locator("#calcType")).to_have_value("exponentiation")
    expect(page.locator("#inputHelp")).to_have_text(
        "Enter exactly two numbers: a base and an exponent.")
    expect(page.locator("#previewResult")).to_contain_text("8")

    page.fill("#calcInputs", "5, 3")
    expect(page.locator("#previewResult")).to_contain_text(re.compile(r"5\s*\^\s*3"))
    expect(page.locator("#previewResult")).to_contain_text("125")

    with page.expect_request(lambda r: r.method == "PATCH"
                             and r.url.endswith(f"/calculations/{calc['id']}")) as req:
        page.click('#editCalculationForm button[type="submit"]')
    assert req.value.post_data_json == {"inputs": [5, 3]}

    expect(page).to_have_url(f"{base_url}/dashboard/view/{calc['id']}")
    expect(page.locator("#calcDetails")).to_contain_text("125")
    stored = requests.get(f"{base_url}/calculations/{calc['id']}", headers=_headers(user)).json()
    assert stored["inputs"] == [5, 3] and stored["result"] == 125


# ---------------------------------------------------------------------------
# Negative: rejected in the browser, nothing sent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("inputs, message", [
    ("2, 3, 4", "exactly two numbers"),
    ("2", "at least two numbers"),
    ("0, -1", "zero to a negative power"),
    ("-8, 0.5", "negative number to a fractional power"),
    ("10, 400", "too large"),
    ("2, x", '"x" is not a valid number'),
], ids=["three-inputs", "one-input", "zero-negative", "negative-fractional", "overflow", "nan"])
def test_add_rejects_invalid_exponentiation(page: Page, base_url: str, user: dict,
                                            inputs, message):
    _open_dashboard(page, base_url, user)
    sent = []
    page.on("request", lambda r: sent.append(r)
            if r.method == "POST" and r.url.endswith("/calculations") else None)

    page.select_option("#calcType", "exponentiation")
    page.fill("#calcInputs", inputs)
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text(re.compile(re.escape(message), re.I))
    expect(page.locator("#calcInputs")).to_have_class(re.compile("border-red-500"))
    assert sent == []
    assert _list_calcs(base_url, user) == []


@pytest.mark.parametrize("new_inputs, message", [
    ("2, 3, 4", "exactly two numbers"),
    ("0, -2", "zero to a negative power"),
    ("-4, 0.5", "fractional power"),
])
def test_edit_rejects_invalid_exponentiation(page: Page, base_url: str, user: dict,
                                             new_inputs, message):
    calc = _create_calc(base_url, user, "exponentiation", [2, 3])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcInputs")).to_have_value("2, 3")
    sent = []
    page.on("request", lambda r: sent.append(r) if r.method == "PATCH" else None)

    page.fill("#calcInputs", new_inputs)
    expect(page.locator("#previewResult")).to_contain_text(re.compile(re.escape(message), re.I))
    page.click('#editCalculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text(re.compile(re.escape(message), re.I))
    assert sent == []
    stored = requests.get(f"{base_url}/calculations/{calc['id']}", headers=_headers(user)).json()
    assert stored["inputs"] == [2, 3] and stored["result"] == 8


# ---------------------------------------------------------------------------
# Negative: rejected by the server
# ---------------------------------------------------------------------------
def test_server_error_for_exponentiation_is_shown(page: Page, base_url: str, user: dict):
    """If the browser check is bypassed, the server's 422 message reaches the page."""
    _open_dashboard(page, base_url, user)
    # Skip the client-side check, as a stale or tampered page would.
    page.evaluate("""() => {
        const original = CalcValidation.validateCalculation;
        CalcValidation.validateCalculation = (type, raw) =>
            type === 'exponentiation' ? { values: [0, -1] } : original(type, raw);
    }""")
    page.select_option("#calcType", "exponentiation")
    page.fill("#calcInputs", "0, -1")
    with page.expect_response(lambda r: r.url.endswith("/calculations")
                              and r.request.method == "POST") as response_info:
        page.click('#calculationForm button[type="submit"]')
    assert response_info.value.status == 422

    expect(page.locator("#errorMessage")).to_contain_text("Cannot raise zero to a negative power")
    assert _list_calcs(base_url, user) == []
