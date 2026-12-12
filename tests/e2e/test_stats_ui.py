"""
Playwright tests for the "Your Stats" card on the dashboard: the empty state,
the numbers and per-operation bars for an existing history, live updates when
a calculation is added or deleted in the page, and a failed stats request.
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
        "first_name": "Stats", "last_name": "Tester",
        "email": f"statsui.{suffix}@example.com", "username": f"statsui_{suffix}",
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


def _open_dashboard(page: Page, base_url: str, user: dict) -> None:
    page.goto(f"{base_url}/login")
    page.evaluate(
        """([token, username]) => {
            localStorage.setItem('access_token', token);
            localStorage.setItem('username', username);
        }""",
        [user["access_token"], user["username"]],
    )
    with page.expect_response("**/calculations/stats"):
        page.goto(f"{base_url}/dashboard")


def _rows(page: Page):
    return page.locator("#statsByType .stats-type-row")


def _bar_width_percent(page: Page, calc_type: str) -> float:
    style = page.locator(f'.stats-type-row[data-type="{calc_type}"] .stats-bar').get_attribute("style")
    return float(re.search(r"width:\s*([\d.]+)%", style).group(1))


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------
def test_empty_history_shows_empty_stats(page: Page, base_url: str, user: dict):
    _open_dashboard(page, base_url, user)

    expect(page.locator("#statTotal")).to_have_text("0")
    expect(page.locator("#statAvgOperands")).to_have_text("–")
    expect(page.locator("#statMostUsed")).to_have_text("–")
    # Three tiles; the average result is only in the API, not on the dashboard.
    expect(page.locator("#statsSection dl > div")).to_have_count(3)
    expect(page.locator("#statAvgResult")).to_have_count(0)
    expect(page.locator("#statsEmpty")).to_be_visible()
    expect(_rows(page)).to_have_count(0)
    expect(page.locator("#statsDates")).to_be_hidden()


def test_existing_history_shows_metrics_and_ranked_bars(page: Page, base_url: str, user: dict):
    _create_calc(base_url, user, "addition", [1, 2, 3])          # 6
    _create_calc(base_url, user, "addition", [4, 4])             # 8
    _create_calc(base_url, user, "addition", [5, 5])             # 10
    _create_calc(base_url, user, "multiplication", [2, 3, 4])    # 24
    _create_calc(base_url, user, "modulus", [17, 5])             # 2
    _open_dashboard(page, base_url, user)

    expect(page.locator("#statTotal")).to_have_text("5")
    expect(page.locator("#statAvgOperands")).to_have_text("2.4")      # 12 inputs / 5
    expect(page.locator("#statMostUsed")).to_have_text("addition")
    expect(page.locator("#statsEmpty")).to_be_hidden()
    expect(page.locator("#statsDates")).to_contain_text("First calculation")

    # One row per operation, largest first; equal counts keep the type order.
    expect(_rows(page)).to_have_count(6)
    order = _rows(page).evaluate_all("rows => rows.map(r => r.dataset.type)")
    assert order == ["addition", "multiplication", "modulus",
                     "subtraction", "division", "exponentiation"]
    counts = page.locator("#statsByType .stats-count").all_text_contents()
    assert counts == ["3", "1", "1", "0", "0", "0"]

    # Bar length is relative to the largest count.
    assert _bar_width_percent(page, "addition") == pytest.approx(100)
    assert _bar_width_percent(page, "multiplication") == pytest.approx(100 / 3, abs=0.01)
    assert _bar_width_percent(page, "division") == 0

    # Hovering a row explains it.
    expect(page.locator('.stats-type-row[data-type="addition"]')).to_have_attribute(
        "title", "addition: 3 calculations (60%)")
    expect(page.locator('.stats-type-row[data-type="modulus"]')).to_have_attribute(
        "title", "modulus: 1 calculation (20%)")


def test_adding_a_calculation_updates_stats(page: Page, base_url: str, user: dict):
    _open_dashboard(page, base_url, user)
    expect(page.locator("#statTotal")).to_have_text("0")

    page.select_option("#calcType", "exponentiation")
    page.fill("#calcInputs", "2, 10")
    with page.expect_response("**/calculations/stats") as stats_response:
        page.click('#calculationForm button[type="submit"]')
    assert stats_response.value.status == 200

    expect(page.locator("#statTotal")).to_have_text("1")
    expect(page.locator("#statMostUsed")).to_have_text("exponentiation")
    expect(page.locator("#statAvgOperands")).to_have_text("2")
    expect(page.locator("#statsEmpty")).to_be_hidden()
    expect(_rows(page).first).to_have_attribute("data-type", "exponentiation")


def test_deleting_a_calculation_updates_stats(page: Page, base_url: str, user: dict):
    _create_calc(base_url, user, "subtraction", [10, 4])
    gone = _create_calc(base_url, user, "division", [9, 3])
    _open_dashboard(page, base_url, user)
    expect(page.locator("#statTotal")).to_have_text("2")

    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response("**/calculations/stats"):
        page.locator(f'tr.calc-row[data-calc-id="{gone["id"]}"]').get_by_role(
            "button", name="Delete").click()

    expect(page.locator("#statTotal")).to_have_text("1")
    expect(page.locator("#statMostUsed")).to_have_text("subtraction")
    expect(page.locator('.stats-type-row[data-type="division"] .stats-count')).to_have_text("0")


# ---------------------------------------------------------------------------
# Negative
# ---------------------------------------------------------------------------
def test_failed_stats_request_shows_message_and_keeps_history(page: Page, base_url: str,
                                                              user: dict):
    calc = _create_calc(base_url, user, "addition", [1, 2])
    page.route("**/calculations/stats", lambda route: route.fulfill(
        status=500, content_type="application/json", body='{"detail": "boom"}'))
    _open_dashboard(page, base_url, user)

    expect(page.locator("#statsError")).to_have_text("Could not load your stats.")
    expect(page.locator("#statTotal")).to_have_text("–")
    # The rest of the dashboard still works.
    expect(page.locator(f'tr.calc-row[data-calc-id="{calc["id"]}"]')).to_have_count(1)


def test_stats_card_is_not_shown_without_login(page: Page, base_url: str):
    page.goto(f"{base_url}/dashboard")
    page.wait_for_url(f"{base_url}/login", timeout=5000)
