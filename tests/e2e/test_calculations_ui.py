"""
Playwright UI tests for the calculation BREAD pages:
dashboard (Browse + Add + Delete), view page (Read + Delete) and edit page (Edit).

Each test registers its own user through the API, so tests are independent.
Most tests log in by putting the token into localStorage (what the login page does);
one test exercises the real login form.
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


def _register_and_login(base_url: str) -> dict:
    suffix = uuid4().hex[:12]
    user = {
        "first_name": "Ui",
        "last_name": "Tester",
        "email": f"ui.{suffix}@example.com",
        "username": f"ui_{suffix}",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }
    r = requests.post(f"{base_url}/users/register", json=user)
    assert r.status_code == 201, r.text
    r = requests.post(f"{base_url}/users/login",
                      json={"username": user["username"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def user(base_url: str) -> dict:
    """A registered user: the login response (access_token, username, ...)."""
    return _register_and_login(base_url)


def _headers(user: dict) -> dict:
    return {"Authorization": f"Bearer {user['access_token']}"}


def _create_calc(base_url: str, user: dict, calc_type: str, inputs: list) -> dict:
    r = requests.post(f"{base_url}/calculations",
                      json={"type": calc_type, "inputs": inputs}, headers=_headers(user))
    assert r.status_code == 201, r.text
    return r.json()


def _list_calcs(base_url: str, user: dict) -> list:
    r = requests.get(f"{base_url}/calculations", headers=_headers(user))
    assert r.status_code == 200, r.text
    return r.json()


def _sign_in(page: Page, base_url: str, user: dict) -> None:
    """Store the token the way the login page does, without the 1s redirect delay."""
    page.goto(f"{base_url}/login")
    page.evaluate(
        """([token, username]) => {
            localStorage.setItem('access_token', token);
            localStorage.setItem('username', username);
        }""",
        [user["access_token"], user["username"]],
    )


def _row(page: Page, calc_id: str):
    return page.locator(f'tr.calc-row[data-calc-id="{calc_id}"]')


# ---------------------------------------------------------------------------
# Positive scenarios
# ---------------------------------------------------------------------------
def test_login_form_reaches_dashboard(page: Page, base_url: str, user: dict):
    page.goto(f"{base_url}/login")
    page.fill("#username", user["username"])
    page.fill("#password", PASSWORD)
    page.click('button[type="submit"]')
    expect(page).to_have_url(f"{base_url}/dashboard")
    expect(page.locator("#layoutUserWelcome")).to_contain_text(user["username"])


def test_browse_shows_existing_calculations(page: Page, base_url: str, user: dict):
    add = _create_calc(base_url, user, "addition", [1, 2])
    mul = _create_calc(base_url, user, "multiplication", [3, 4])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")

    expect(page.locator("tr.calc-row")).to_have_count(2)
    expect(_row(page, add["id"]).locator(".calc-result")).to_have_text("3")
    expect(_row(page, mul["id"]).locator(".calc-result")).to_have_text("12")
    # Newest first
    expect(page.locator("tr.calc-row").first).to_have_attribute("data-calc-id", mul["id"])


def test_browse_empty_state(page: Page, base_url: str, user: dict):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations found")


@pytest.mark.parametrize("calc_type, inputs, expected", [
    ("addition", "2, 3, 4", "9"),
    ("subtraction", "10, 3, 2", "5"),
    ("multiplication", "2, 3, 4", "24"),
    ("division", "100, 4", "25"),
    ("addition", "-1.5, 2e1", "18.5"),
])
def test_add_calculation(page: Page, base_url: str, user: dict, calc_type, inputs, expected):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    page.select_option("#calcType", calc_type)
    page.fill("#calcInputs", inputs)
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#successMessage")).to_have_text(f"Calculation complete: {expected}")
    calcs = _list_calcs(base_url, user)
    assert len(calcs) == 1 and calcs[0]["type"] == calc_type
    expect(_row(page, calcs[0]["id"]).locator(".calc-result")).to_have_text(expected)
    expect(page.locator("#calcInputs")).to_have_value("")  # form was reset


def test_read_calculation_from_dashboard(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "subtraction", [20, 5])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    _row(page, calc["id"]).get_by_role("link", name="View").click()

    expect(page).to_have_url(f"{base_url}/dashboard/view/{calc['id']}")
    details = page.locator("#calcDetails")
    expect(details).to_contain_text("15")
    expect(details).to_contain_text("subtraction")
    expect(details).to_contain_text("20, 5")
    expect(details).to_contain_text(calc["id"])


def test_edit_calculation(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "multiplication", [10, 2])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    _row(page, calc["id"]).get_by_role("link", name="Edit").click()

    expect(page).to_have_url(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcType")).to_have_value("multiplication")
    expect(page.locator("#calcInputs")).to_have_value("10, 2")

    page.fill("#calcInputs", "6, 7")
    expect(page.locator("#previewResult")).to_contain_text("42")  # live preview
    # The edit form sends a PATCH with only the inputs; the type is left as it is.
    with page.expect_request(lambda r: r.method == "PATCH"
                             and r.url.endswith(f"/calculations/{calc['id']}")) as req:
        page.click('#editCalculationForm button[type="submit"]')
    assert req.value.post_data_json == {"inputs": [6, 7]}

    # Redirects to the view page showing the new result
    expect(page).to_have_url(f"{base_url}/dashboard/view/{calc['id']}")
    expect(page.locator("#calcDetails")).to_contain_text("42")

    stored = requests.get(f"{base_url}/calculations/{calc['id']}", headers=_headers(user)).json()
    assert stored["inputs"] == [6, 7] and stored["result"] == 42
    assert stored["type"] == "multiplication"


def test_delete_calculation_from_dashboard(page: Page, base_url: str, user: dict):
    keep = _create_calc(base_url, user, "addition", [1, 1])
    gone = _create_calc(base_url, user, "addition", [2, 2])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")

    page.once("dialog", lambda dialog: dialog.accept())
    _row(page, gone["id"]).get_by_role("button", name="Delete").click()

    expect(page.locator("#successMessage")).to_have_text("Calculation deleted successfully")
    expect(_row(page, gone["id"])).to_have_count(0)
    expect(_row(page, keep["id"])).to_have_count(1)
    assert [c["id"] for c in _list_calcs(base_url, user)] == [keep["id"]]


def test_delete_calculation_from_view_page(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "division", [9, 3])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/view/{calc['id']}")
    expect(page.locator("#calcDetails")).to_contain_text("3")

    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#deleteBtn")

    expect(page).to_have_url(f"{base_url}/dashboard")
    assert _list_calcs(base_url, user) == []


def test_cancelling_delete_keeps_calculation(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "addition", [4, 4])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")

    page.once("dialog", lambda dialog: dialog.dismiss())
    _row(page, calc["id"]).get_by_role("button", name="Delete").click()

    expect(_row(page, calc["id"])).to_have_count(1)
    assert len(_list_calcs(base_url, user)) == 1


# ---------------------------------------------------------------------------
# Negative scenarios: invalid input (client-side validation)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("calc_type, inputs, message", [
    ("addition", "", "at least two numbers"),
    ("addition", "5", "at least two numbers"),
    ("addition", "5, abc", '"abc" is not a valid number'),
    ("addition", "5, 6abc", '"6abc" is not a valid number'),
    ("addition", "5,,6", "empty value"),
    ("division", "10, 0", "Division by zero"),
])
def test_add_rejects_invalid_input(page: Page, base_url: str, user: dict,
                                   calc_type, inputs, message):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations found")

    page.select_option("#calcType", calc_type)
    page.fill("#calcInputs", inputs)
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text(re.compile(re.escape(message), re.I))
    expect(page.locator("#calcInputs")).to_have_class(re.compile("border-red-500"))
    assert _list_calcs(base_url, user) == []  # nothing was sent to the server


def test_add_rejects_invalid_operation_type(page: Page, base_url: str, user: dict):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    # Tamper with the <select> the way a user could with dev tools.
    page.eval_on_selector("#calcType", "el => { el.options[0].value = 'square_root'; el.selectedIndex = 0; }")
    page.fill("#calcInputs", "1, 2")
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text("valid operation type")
    assert _list_calcs(base_url, user) == []


@pytest.mark.parametrize("calc_type, original, new_inputs, message", [
    ("addition", [1, 2], "1, x", '"x" is not a valid number'),
    ("addition", [1, 2], "7", "at least two numbers"),
    ("division", [8, 2], "8, 0", "Division by zero"),
])
def test_edit_rejects_invalid_input(page: Page, base_url: str, user: dict,
                                    calc_type, original, new_inputs, message):
    calc = _create_calc(base_url, user, calc_type, original)
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcInputs")).not_to_have_value("")

    page.fill("#calcInputs", new_inputs)
    expect(page.locator("#previewResult")).to_contain_text(re.compile(re.escape(message), re.I))
    page.click('#editCalculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text(re.compile(re.escape(message), re.I))
    expect(page).to_have_url(f"{base_url}/dashboard/edit/{calc['id']}")
    stored = requests.get(f"{base_url}/calculations/{calc['id']}", headers=_headers(user)).json()
    assert stored["inputs"] == original


# ---------------------------------------------------------------------------
# Negative scenarios: unauthorized access
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/dashboard", f"/dashboard/view/{uuid4()}", f"/dashboard/edit/{uuid4()}"])
def test_pages_redirect_to_login_without_token(page: Page, base_url: str, path: str):
    page.goto(f"{base_url}{path}")
    expect(page).to_have_url(f"{base_url}/login")


@pytest.mark.parametrize("path", ["/dashboard", f"/dashboard/view/{uuid4()}", f"/dashboard/edit/{uuid4()}"])
def test_invalid_token_redirects_to_login(page: Page, base_url: str, path: str):
    page.goto(f"{base_url}/login")
    page.evaluate("localStorage.setItem('access_token', 'not-a-real-token')")
    page.goto(f"{base_url}{path}")

    expect(page).to_have_url(f"{base_url}/login")
    assert page.evaluate("localStorage.getItem('access_token')") is None


def test_wrong_password_shows_error(page: Page, base_url: str, user: dict):
    page.goto(f"{base_url}/login")
    page.fill("#username", user["username"])
    page.fill("#password", "WrongPass123!")
    page.click('button[type="submit"]')

    expect(page.locator("#errorMessage")).to_contain_text("Invalid username or password")
    expect(page).to_have_url(f"{base_url}/login")


@pytest.mark.parametrize("page_kind", ["view", "edit"])
def test_other_users_calculation_is_not_shown(page: Page, base_url: str, user: dict, page_kind):
    owner = _register_and_login(base_url)
    calc = _create_calc(base_url, owner, "addition", [5, 5])

    _sign_in(page, base_url, user)  # a different user
    page.goto(f"{base_url}/dashboard/{page_kind}/{calc['id']}")

    expect(page.locator("#errorState")).to_be_visible()
    expect(page.locator("#errorState")).to_contain_text("Calculation Not Found")
    # The owner's calculation is untouched
    assert requests.get(f"{base_url}/calculations/{calc['id']}",
                        headers=_headers(owner)).json()["inputs"] == [5, 5]


@pytest.mark.parametrize("page_kind", ["view", "edit"])
@pytest.mark.parametrize("calc_id", [str(uuid4()), "not-a-uuid"], ids=["missing", "malformed"])
def test_missing_or_malformed_id_shows_not_found(page: Page, base_url: str, user: dict,
                                                 page_kind, calc_id):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/{page_kind}/{calc_id}")
    expect(page.locator("#errorState")).to_be_visible()


# ---------------------------------------------------------------------------
# Negative scenarios: error responses from the server
# ---------------------------------------------------------------------------
def test_add_shows_server_error_message(page: Page, base_url: str, user: dict):
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")

    def fail_post(route):
        if route.request.method == "POST":
            route.fulfill(status=400, json={"detail": "Server rejected this calculation"})
        else:
            route.continue_()

    page.route("**/calculations", fail_post)
    page.fill("#calcInputs", "1, 2")
    page.click('#calculationForm button[type="submit"]')

    expect(page.locator("#errorMessage")).to_have_text("Server rejected this calculation")
    expect(page.locator('#calculationForm button[type="submit"]')).to_be_enabled()


def test_add_shows_validation_error_list_readably(page: Page, base_url: str, user: dict):
    """A 422 response has a list in `detail`; it must not show as [object Object]."""
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard")
    page.route("**/calculations", lambda route: route.fulfill(
        status=422, json={"detail": [{"msg": "Value error, Cannot divide by zero"}]}
    ) if route.request.method == "POST" else route.continue_())

    page.fill("#calcInputs", "1, 2")
    page.click('#calculationForm button[type="submit"]')
    expect(page.locator("#errorMessage")).to_have_text("Cannot divide by zero")


def test_edit_shows_server_error_message(page: Page, base_url: str, user: dict):
    calc = _create_calc(base_url, user, "addition", [1, 2])
    _sign_in(page, base_url, user)
    page.goto(f"{base_url}/dashboard/edit/{calc['id']}")
    expect(page.locator("#calcInputs")).to_have_value("1, 2")

    page.route(f"**/calculations/{calc['id']}", lambda route: route.fulfill(
        status=400, json={"detail": "Cannot divide by zero."}
    ) if route.request.method == "PATCH" else route.continue_())

    page.fill("#calcInputs", "3, 4")
    page.click('#editCalculationForm button[type="submit"]')
    expect(page.locator("#errorMessage")).to_have_text("Cannot divide by zero.")
    expect(page).to_have_url(f"{base_url}/dashboard/edit/{calc['id']}")


def test_dashboard_load_failure_shows_retry(page: Page, base_url: str, user: dict):
    _sign_in(page, base_url, user)
    page.route("**/calculations", lambda route: route.fulfill(status=500, body="boom"))
    page.goto(f"{base_url}/dashboard")

    expect(page.locator("#calculationsTable")).to_contain_text("Failed to load calculations")
    page.unroute("**/calculations")
    page.click("#retryButton")
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations found")
