import pytest
from playwright.sync_api import expect

from models import Shift, ShiftLocation
from tests.e2e.test_lead_location import (  # noqa: F401  (fixtures)
    faked, located, start_shift, wait_for,
)

pytestmark = pytest.mark.e2e


def points(app):
    with app.app_context():
        return [
            (loc.shift_id, loc.kind, loc.latitude, loc.longitude, loc.accuracy_m)
            for loc in ShiftLocation.query.order_by(ShiftLocation.id)
        ]


def end_shift(page):
    page.locator("#end-shift-btn").click()
    expect(page.locator("#start-shift-btn")).to_be_visible()


def only_shift_id(app):
    with app.app_context():
        return Shift.query.one().id


def test_start_and_end_are_stored(app, located, app_url):
    start_shift(located, app_url)
    wait_for(lambda: len(points(app)) == 1)
    located.context.set_geolocation({"latitude": 40.7140, "longitude": -74.0050, "accuracy": 20})

    end_shift(located)

    stored = wait_for(lambda: len(points(app)) == 2 and points(app))
    shift_id = only_shift_id(app)
    assert stored == [
        (shift_id, "start", 40.7128, -74.006, 8),
        (shift_id, "end", 40.7140, -74.005, 20),
    ]


def test_stale_readings_are_skipped(app, faked, app_url):
    start_shift(faked, app_url)
    faked.evaluate("deliverReading(1, 1, 5, 48000)")
    faked.evaluate("deliverReading(40.7128, -74.006, 8, 0)")
    wait_for(lambda: len(points(app)) == 1)

    end_shift(faked)
    faked.evaluate("deliverReading(2, 2, 5, 48000)")
    faked.evaluate("deliverReading(40.7140, -74.0050, 15, 0)")

    stored = wait_for(lambda: len(points(app)) == 2 and points(app))
    assert [row[1:3] for row in stored] == [("start", 40.7128), ("end", 40.7140)]


def test_shift_ends_without_waiting_for_a_location(app, faked, app_url, dialogs):
    faked.clock.install()
    start_shift(faked, app_url)

    end_shift(faked)  # No reading ever arrives

    def has_ended():
        with app.app_context():
            return Shift.query.filter(Shift.end_time.isnot(None)).count() == 1

    wait_for(has_ended)
    faked.clock.run_for(16_000)  # Past the 15-second wait
    assert faked.evaluate("watches.size") == 0
    assert points(app) == []
    assert dialogs == []


def test_denied_location_does_not_stop_the_shift(app, page, app_url, dialogs):
    page.context.clear_permissions()
    start_shift(page, app_url)
    expect(page.locator("#location-note")).to_contain_text("Location is off")

    end_shift(page)

    assert points(app) == []
    assert dialogs == []


def test_restored_shift_takes_an_end_but_no_new_start(app, faked, app_url, own_device, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)
    faked.goto(app_url)
    expect(faked.locator("#end-shift-btn")).to_be_visible()
    assert faked.evaluate("watches.size") == 0

    end_shift(faked)
    faked.evaluate("deliverReading(40.7140, -74.0050, 15, 0)")

    stored = wait_for(lambda: points(app))
    assert stored == [(shift_id, "end", 40.7140, -74.005, 15)]


# While the yellow box shows, Start is likely to be refused, so asking for location would be for nothing


def open_with_box(page, app_url, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)
    page.goto(app_url)
    expect(page.locator("#other-shift")).to_be_visible()
    return shift_id


def test_a_refused_start_does_not_ask_for_location(app, faked, app_url, make_shift, recent_start):
    open_with_box(faked, app_url, make_shift, recent_start)

    faked.locator("#start-shift-btn").click()

    expect(faked.locator("#shift-note")).to_have_text("A new shift wasn't started.")
    assert faked.evaluate("watches.size") == 0


def test_without_the_box_location_is_read_at_the_tap(app, faked, app_url):
    faked.goto(app_url)
    faked.wait_for_load_state("networkidle")
    faked.route("**/api/shift/active", lambda route: None)  # The server hasn't answered yet

    faked.locator("#start-shift-btn").click()

    expect(faked.locator("#shift-note")).to_have_text("Checking signal…")
    assert faked.evaluate("watches.size") == 1


def test_an_out_of_date_box_still_gets_a_start_location(app, faked, app_url, make_shift, recent_start):
    other = open_with_box(faked, app_url, make_shift, recent_start)
    ended = app.test_client().post(f"/api/shift/{other}/end-from-elsewhere", json={"confirm": True})
    assert ended.status_code == 200

    faked.locator("#start-shift-btn").click()
    expect(faked.locator("#log-lead-btn")).to_be_enabled()
    faked.evaluate("deliverReading(40.7128, -74.006, 8, 0)")

    stored = wait_for(lambda: points(app))
    assert len(stored) == 1
    assert stored[0][0] != other
    assert stored[0][1:] == ("start", 40.7128, -74.006, 8)


@pytest.mark.expects_failed_requests
def test_with_the_box_and_no_signal_location_is_read_when_it_asks(app, faked, app_url, make_shift, recent_start):
    other = open_with_box(faked, app_url, make_shift, recent_start)
    faked.context.set_offline(True)

    faked.locator("#start-shift-btn").click()
    expect(faked.locator("#anyway-dialog")).to_be_visible()
    # Before the answer, which can come too late for a reading to count
    assert faked.evaluate("watches.size") == 1
    faked.evaluate("deliverReading(40.7128, -74.006, 8, 0)")
    confirm = faked.get_by_role("button", name="Start anyway")
    expect(confirm).to_be_enabled()
    confirm.click()
    expect(faked.locator("#log-lead-btn")).to_be_enabled()
    faked.context.set_offline(False)

    # Not wait_for: the page has to keep running to notice the signal
    expect(faked.locator("#send-note")).to_be_empty(timeout=10_000)
    stored = wait_for(lambda: points(app))
    assert len(stored) == 1
    assert stored[0][0] != other
    assert stored[0][1:] == ("start", 40.7128, -74.006, 8)
