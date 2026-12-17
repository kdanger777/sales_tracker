import pytest
from playwright.sync_api import expect

from models import Shift
from tests.e2e.test_lead_location import wait_for

pytestmark = pytest.mark.e2e

PASSWORD = "correct horse battery"


@pytest.mark.expects_401
def test_sign_in_then_expired_session_returns_to_login(app, page, app_url):
    app.config["APP_PASSWORD"] = PASSWORD
    page.goto(app_url)
    expect(page).to_have_url(f"{app_url}/login")

    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()

    with app.app_context():
        wait_for(lambda: Shift.query.count() == 1)  # The start is sent in the background
    app.config["APP_PASSWORD"] = "a different password"
    with page.expect_response("**/api/lead/add") as response:
        page.locator("#log-lead-btn").click()
    assert response.value.status == 401
    expect(page).to_have_url(f"{app_url}/login")


def test_sign_out_button(app, page, app_url):
    app.config["APP_PASSWORD"] = PASSWORD
    page.goto(app_url)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("button", name="Sign out").click()

    expect(page.get_by_label("Password")).to_be_visible()
    page.goto(app_url)
    expect(page).to_have_url(f"{app_url}/login")
