import time
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from models import Lead, LeadLocation

pytestmark = pytest.mark.e2e

HOME = {"latitude": 40.7128, "longitude": -74.006, "accuracy": 8}


def wait_for(check, timeout=5.0):
    """Polls the database until check() returns something truthy, and returns it."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError("timed out waiting for the database")


def locations(app):
    with app.app_context():
        return [
            (loc.lead_id, loc.latitude, loc.longitude, loc.accuracy_m, loc.captured_at)
            for loc in LeadLocation.query.order_by(LeadLocation.lead_id)
        ]


def lead_ids(app):
    with app.app_context():
        return [lead.id for lead in Lead.query.order_by(Lead.id)]


def start_shift(page, app_url):
    page.goto(app_url)
    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()


def log_lead(page, count):
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text(str(count))
    page.wait_for_timeout(600)  # Past the double-click cooldown


@pytest.fixture
def located(page, app_url):
    page.context.grant_permissions(["geolocation"], origin=app_url)
    page.context.set_geolocation(HOME)
    return page


def test_each_lead_stores_where_it_happened(app, located, app_url):
    start_shift(located, app_url)

    log_lead(located, 1)
    log_lead(located, 2)

    stored = wait_for(lambda: len(locations(app)) == 2 and locations(app))
    first, second = lead_ids(app)
    assert [row[:4] for row in stored] == [
        (first, 40.7128, -74.006, 8),
        (second, 40.7128, -74.006, 8),
    ]
    now = datetime.utcnow()
    assert all(now - timedelta(minutes=1) < row[4] <= now + timedelta(seconds=5) for row in stored)
    expect(located.locator("#location-note")).to_be_hidden()


def test_reading_is_reused_for_at_most_ten_seconds(app, located, app_url):
    """Two leads seconds apart are at the same door; past that a fresh reading is taken."""
    start_shift(located, app_url)
    log_lead(located, 1)
    wait_for(lambda: len(locations(app)) == 1)
    located.context.set_geolocation({"latitude": 40.7140, "longitude": -74.0050, "accuracy": 20})

    located.wait_for_timeout(10_500)
    log_lead(located, 2)

    stored = wait_for(lambda: len(locations(app)) == 2 and locations(app))
    assert stored[1][1:4] == (40.7140, -74.005, 20)


def test_denied_location_still_saves_lead_without_a_popup(app, page, app_url, dialogs):
    page.context.clear_permissions()
    start_shift(page, app_url)

    log_lead(page, 1)

    expect(page.locator("#location-note")).to_contain_text("Location is off")
    assert lead_ids(app) and locations(app) == []
    assert dialogs == []


def test_slow_location_does_not_delay_the_lead(app, located, app_url):
    start_shift(located, app_url)
    # Readings never arrive, as when GPS can't get a fix
    located.evaluate(
        "navigator.geolocation.getCurrentPosition = () => {}"
    )

    located.locator("#log-lead-btn").click()

    expect(located.locator("#lead-count")).to_have_text("1", timeout=1000)
    assert len(lead_ids(app)) == 1
    assert locations(app) == []
