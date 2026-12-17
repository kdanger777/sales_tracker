import time
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from models import Lead, LeadLocation

pytestmark = pytest.mark.e2e

HOME = {"latitude": 40.7128, "longitude": -74.006, "accuracy": 8}

# Replaces the browser's location service with readings this test controls.
# window.deliverReading(lat, lon, accuracy, ageMs) sends one to every active watch,
# as iOS Safari does when it hands back a cached reading.
FAKE_GEOLOCATION = """
window.watches = new Map();
let nextWatchId = 1;
Geolocation.prototype.watchPosition = function (onReading) {
    const id = nextWatchId++;
    window.watches.set(id, onReading);
    return id;
};
Geolocation.prototype.clearWatch = function (id) { window.watches.delete(id); };
window.deliverReading = (latitude, longitude, accuracy, ageMs) => {
    const reading = {coords: {latitude, longitude, accuracy}, timestamp: Date.now() - ageMs};
    [...window.watches.values()].forEach(onReading => onReading(reading));
};
"""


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


@pytest.fixture
def faked(page):
    """A page whose location readings arrive only when the test sends them."""
    page.add_init_script(FAKE_GEOLOCATION)
    return page


def test_each_lead_stores_where_it_happened(app, located, app_url):
    start_shift(located, app_url)

    log_lead(located, 1)
    wait_for(lambda: len(locations(app)) == 1)
    located.context.set_geolocation({"latitude": 40.7140, "longitude": -74.0050, "accuracy": 20})
    log_lead(located, 2)

    stored = wait_for(lambda: len(locations(app)) == 2 and locations(app))
    first, second = lead_ids(app)
    assert [row[:4] for row in stored] == [
        (first, 40.7128, -74.006, 8),
        (second, 40.7140, -74.005, 20),
    ]
    now = datetime.utcnow()
    assert all(now - timedelta(minutes=1) < row[4] <= now + timedelta(seconds=5) for row in stored)
    expect(located.locator("#location-note")).to_be_hidden()


def test_stale_cached_reading_is_skipped_for_a_fresh_one(app, faked, app_url):
    """iOS Safari answers at once with an old cached reading, then sends a fresh one."""
    start_shift(faked, app_url)
    log_lead(faked, 1)

    faked.evaluate("deliverReading(1, 1, 5, 48000)")  # From the previous door, 48 s ago
    faked.evaluate("deliverReading(40.7140, -74.0050, 15, 0)")

    stored = wait_for(lambda: locations(app))
    assert stored[0][1:4] == (40.7140, -74.005, 15)


def test_reading_from_just_before_the_tap_is_used(app, faked, app_url):
    start_shift(faked, app_url)
    log_lead(faked, 1)

    faked.evaluate("deliverReading(40.7140, -74.0050, 15, 9000)")

    stored = wait_for(lambda: locations(app))
    assert stored[0][1:4] == (40.7140, -74.005, 15)


def test_only_stale_readings_means_no_location(app, faked, app_url):
    faked.clock.install()
    start_shift(faked, app_url)
    log_lead(faked, 1)

    faked.evaluate("deliverReading(1, 1, 5, 48000)")
    faked.clock.run_for(16_000)  # Past the 15-second wait

    expect(faked.locator("#location-note")).to_contain_text("Couldn't get a location")
    assert locations(app) == []
    assert faked.evaluate("watches.size") == 0  # Stopped watching, so GPS can rest


def test_denied_location_still_saves_lead_without_a_popup(app, page, app_url, dialogs):
    page.context.clear_permissions()
    start_shift(page, app_url)

    log_lead(page, 1)

    expect(page.locator("#location-note")).to_contain_text("Location is off")
    assert wait_for(lambda: lead_ids(app)) and locations(app) == []
    assert dialogs == []


def test_slow_location_does_not_delay_the_lead(app, faked, app_url):
    start_shift(faked, app_url)

    faked.locator("#log-lead-btn").click()  # No reading ever arrives

    expect(faked.locator("#lead-count")).to_have_text("1", timeout=1000)
    wait_for(lambda: len(lead_ids(app)) == 1)
    assert locations(app) == []
