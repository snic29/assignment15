"""
Playwright tests for the modulus operation in the calculation pages: adding it
from the dashboard, seeing it on the view page, editing it with the live preview
(which must agree with the server on negative numbers), and the inputs the
browser rejects before anything is sent.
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
        "first_name": "Mod", "last_name": "Tester",
        "email": f"modui.{suffix}@example.com", "username": f"modui_{suffix}",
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


def _get_calc(base_url: str, user: dict, calc_id: str) -> dict:
    return requests.get(f"{base_url}/calculations/{calc_id}", headers=_headers(user)).json()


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
def test_modulus_is_offered_with_its_own_hint(page: Page, base_url: str, user: dict):
    _open_dashboard(page, base_url, user)
    expect(page.locator("#calcType option[value=modulus]")).to_have_count(1)

    page.select_option("#calcType", "modulus")
    expect(page.locator("#calcInputsHint")).to_contain_text("keeps the remainder")
    expect(page.locator("#calcInputs")).to_have_attribute("placeholder", "e.g. 17, 5")


@pytest.mark.parametrize("inputs, expected", [
    ("17, 5", "2"),
    ("100, 7, 3", "2"),
    ("7.5, 2", "1.5"),
    ("-7, 3", "2"),
])
def test_add_modulus_from_dashboard(page: Page, base_url: str, user: dict, inputs, expected):
    _open_dashboard(page, base_url, user)
    page.select_option("#calcType", "modulus")
    page.fill("#calcInputs", inputs)
    with page.expect_response(lambda r: r.url.endswith("/calculations")
                              and r.request.method == "POST") as response_info:
        page.click('#calculationForm button[type="submit"]')
    assert response_info.value.status == 201

    expect(page.locator("#successMessage")).to_have_text(f"Calculation complete: {expected}")
    calcs = _list_calcs(base_url, user)
    assert len(calcs) == 1 and calcs[0]["type"] == "modulus"
    row = _row(page, calcs[0]["id"])
    expect(row.locator(".calc-result")).to_have_text(expected)
    expect(row).to_contain_text("modulus")


def test_view_page_shows_modulus(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "modulus", [29, 6])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/view/{calc['id']}")

    expect(page.locator("#calcDetails")).to_contain_text("modulus")
    visual = page.locator("#calculationVisual")
    expect(visual).to_contain_text("modulus Operation")
    expect(visual).to_contain_text(re.compile(r"29\s*%\s*6"))
    expect(visual).to_contain_text("5")


@pytest.mark.parametrize("new_inputs, expected", [
    ("50, 8, 3", "2"),
    ("-7, 3", "2"),     # JavaScript's own % would give -1
    ("7, -3", "-2"),    # ...and 1 here
], ids=["chain", "negative-dividend", "negative-divisor"])
def test_edit_modulus_preview_matches_server(page: Page, base_url: str, user: dict,
                                             new_inputs, expected):
    calc = _create_calc(base_url, user, "modulus", [17, 5])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcType")).to_have_value("modulus")

    page.fill("#calcInputs", new_inputs)
    preview_result = page.locator("#previewResult .text-2xl")
    expect(preview_result).to_have_text(expected)

    page.click('#editCalculationForm button[type="submit"]')
    expect(page).to_have_url(f"{base_url}/dashboard/view/{calc['id']}")
    stored = _get_calc(base_url, user, calc["id"])
    assert stored["result"] == float(expected)  # the preview showed what was stored


# ---------------------------------------------------------------------------
# Negative: rejected in the browser, nothing sent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("inputs, message", [
    ("10, 0", "modulus by zero"),
    ("10, 3, 0", "modulus by zero"),
    ("10", "at least two numbers"),
    ("10, x", '"x" is not a valid number'),
], ids=["zero", "zero-later", "one-input", "nan"])
def test_add_rejects_invalid_modulus(page: Page, base_url: str, user: dict, inputs, message):
    _open_dashboard(page, base_url, user)
    sent = []
    page.on("request", lambda r: sent.append(r)
            if r.method == "POST" and r.url.endswith("/calculations") else None)

    page.select_option("#calcType", "modulus")
    page.fill("#calcInputs", inputs)
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text(re.compile(re.escape(message), re.I))
    expect(page.locator("#calcInputs")).to_have_class(re.compile("border-red-500"))
    assert sent == []
    assert _list_calcs(base_url, user) == []


def test_edit_rejects_modulus_by_zero(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "modulus", [17, 5])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcInputs")).to_have_value("17, 5")
    sent = []
    page.on("request", lambda r: sent.append(r) if r.method == "PATCH" else None)

    page.fill("#calcInputs", "17, 0")
    page.click('#editCalculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text("modulus by zero")
    assert sent == []
    assert _get_calc(base_url, user, calc["id"])["result"] == 2


# ---------------------------------------------------------------------------
# Negative: rejected by the server
# ---------------------------------------------------------------------------
def test_server_error_for_modulus_is_shown(page: Page, base_url: str, user: dict):
    """If the browser check is bypassed, the server's 422 message reaches the page."""
    _open_dashboard(page, base_url, user)
    page.evaluate("""() => {
        const original = CalcValidation.validateCalculation;
        CalcValidation.validateCalculation = (type, raw) =>
            type === 'modulus' ? { values: [10, 0] } : original(type, raw);
    }""")
    page.select_option("#calcType", "modulus")
    page.fill("#calcInputs", "10, 0")
    with page.expect_response(lambda r: r.url.endswith("/calculations")
                              and r.request.method == "POST") as response_info:
        page.click('#calculationForm button[type="submit"]')
    assert response_info.value.status == 422

    expect(page.locator("#errorMessage")).to_contain_text("Cannot take the modulus by zero")
    assert _list_calcs(base_url, user) == []
