"""Working without signal: every tap counts, and none is lost or counted twice."""

from datetime import datetime, timezone

import pytest
from playwright.sync_api import expect

from models import Lead, LeadLocation, Shift, ShiftLocation, ShiftMap, db
from tests.e2e.test_dashboard import phone
from tests.e2e.test_lead_location import faked, located, log_lead  # noqa: F401  (fixtures)

pytestmark = [pytest.mark.e2e, pytest.mark.expects_failed_requests]

PASSWORD = "correct horse battery"


def eventually(page, check, timeout=10.0):
    """Waits for check(). Not time.sleep: route handlers only run while Playwright is being used."""
    for _ in range(int(timeout * 10)):
        if check():
            return
        page.wait_for_timeout(100)
    raise AssertionError("timed out")


def counts(app):
    with app.app_context():
        return Shift.query.count(), Lead.query.count(), Shift.query.filter(Shift.end_time.isnot(None)).count()


def waiting(page):
    return page.evaluate("waitingItems().map(item => item.type)")


def open_app(page, app_url):
    page.goto(app_url)
    page.wait_for_load_state("networkidle")


def signal_lost(page):
    page.context.set_offline(True)


def signal_back(page):
    page.context.set_offline(False)


def confirm(page, text):
    button = page.get_by_role("button", name=text)
    expect(button).to_be_enabled()
    button.click()
    expect(page.locator("#anyway-dialog")).to_be_hidden()


def start_anyway(page):
    page.locator("#start-shift-btn").click()
    confirm(page, "Start anyway")
    expect(page.locator("#log-lead-btn")).to_be_enabled()


def end_anyway(page):
    page.locator("#end-shift-btn").click()
    confirm(page, "End anyway")
    expect(page.locator("#start-shift-btn")).to_be_visible()


def start_online(app, page, app_url):
    open_app(page, app_url)
    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    eventually(page, lambda: counts(app)[0] == 1 and not waiting(page))


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# A whole shift without signal


def test_whole_shift_without_signal(app, located, app_url, dialogs):  # noqa: F811
    def phone_reads_location():
        # The emulator repeats its last reading, which goes stale if this takes over 10 seconds
        located.context.set_geolocation({"latitude": 40.7128, "longitude": -74.006, "accuracy": 8})

    open_app(located, app_url)
    signal_lost(located)
    phone_reads_location()
    start_anyway(located)
    phone_reads_location()
    log_lead(located, 1)
    phone_reads_location()
    log_lead(located, 2)
    phone_reads_location()
    end_anyway(located)
    tapped_by = now()

    expect(located.locator("#shift-note")).to_have_text("Shift ended. You logged 2 leads.")
    expect(located.locator("#send-note")).to_contain_text("2 leads, a shift start and a shift end waiting to send")
    expect(located.locator("#send-note")).to_contain_text("card and map will appear once everything has been sent")
    expect(located.locator("#finishing-screen")).to_be_hidden()
    expect(located.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")
    assert counts(app) == (0, 0, 0)
    located.wait_for_timeout(2000)  # So a time taken on arrival would be clearly later

    signal_back(located)

    eventually(located, lambda: counts(app) == (1, 2, 1) and not waiting(located))
    with app.app_context():
        shift = Shift.query.one()
        assert shift.start_time <= min(found.timestamp for found in Lead.query)
        assert max(found.timestamp for found in Lead.query) <= shift.end_time <= tapped_by
        assert (LeadLocation.query.count(), ShiftLocation.query.count()) == (2, 2)
    expect(located.locator("#send-note")).to_be_empty()
    expect(located.locator(".shift-card-leads")).to_have_text("2 leads")
    located.locator("#past-shifts").scroll_into_view_if_needed()
    expect(located.locator(".shift-card-map img")).to_be_visible()
    expect(located.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")
    assert dialogs == []


def test_two_shifts_without_signal_stay_separate(app, page, app_url):
    open_app(page, app_url)
    signal_lost(page)
    start_anyway(page)
    log_lead(page, 1)
    end_anyway(page)
    expect(page.locator("#start-shift-btn")).to_be_enabled()
    start_anyway(page)
    log_lead(page, 1)
    log_lead(page, 2)
    expect(page.locator("#daily-progress-text")).to_have_text("3/15 Leads (20%)")
    end_anyway(page)

    signal_back(page)

    eventually(page, lambda: counts(app) == (2, 3, 2))
    with app.app_context():
        assert [s.leads.count() for s in Shift.query.order_by(Shift.start_time)] == [1, 2]


def test_signal_lost_during_a_shift(app, page, app_url):
    start_online(app, page, app_url)
    log_lead(page, 1)
    eventually(page, lambda: counts(app)[1] == 1)

    signal_lost(page)
    log_lead(page, 2)
    expect(page.locator("#send-note")).to_contain_text("1 lead waiting to send")
    signal_back(page)

    eventually(page, lambda: counts(app)[1] == 2)
    expect(page.locator("#send-note")).to_be_empty()


# The "anyway" message


@pytest.mark.parametrize("how", ["button", "Escape"])
def test_cancelling_start_starts_nothing(app, page, app_url, how):
    open_app(page, app_url)
    signal_lost(page)
    page.locator("#start-shift-btn").click()
    expect(page.locator("#anyway-text")).to_have_text(
        "No signal. Start the shift anyway? It will be sent when you're back online."
    )

    if how == "button":
        page.get_by_role("button", name="Cancel").click()
    else:
        page.keyboard.press("Escape")

    expect(page.locator("#anyway-dialog")).to_be_hidden()
    expect(page.locator("#start-shift-btn")).to_be_enabled()
    expect(page.locator("#log-lead-btn")).to_be_disabled()
    signal_back(page)
    page.wait_for_timeout(800)
    assert counts(app) == (0, 0, 0)
    assert waiting(page) == []


def test_cancelling_end_keeps_the_shift_running(app, page, app_url):
    start_online(app, page, app_url)
    signal_lost(page)
    page.locator("#end-shift-btn").click()

    page.get_by_role("button", name="Cancel").click()

    expect(page.locator("#end-shift-btn")).to_be_enabled()
    log_lead(page, 1)
    signal_back(page)
    eventually(page, lambda: counts(app) == (1, 1, 0))


def test_second_tap_of_a_double_tap_cannot_confirm(page, app_url):
    open_app(page, app_url)
    signal_lost(page)
    # Checked inside the page, as a slow test run could outlast the 500 ms
    disabled_as_it_opens = page.evaluate(
        """async () => {
            document.getElementById('start-shift-btn').click();
            await Promise.resolve();
            for (let i = 0; i < 10 && !document.getElementById('anyway-dialog').open; i++) await Promise.resolve();
            return document.getElementById('anyway-dialog').open
                && document.getElementById('anyway-confirm-btn').disabled;
        }"""
    )

    assert disabled_as_it_opens
    expect(page.locator("#anyway-confirm-btn")).to_be_enabled()


def test_unreachable_server_asks_even_with_a_connection(page, app_url):
    open_app(page, app_url)
    page.route("**/api/shift/active", lambda route: route.abort())

    page.locator("#start-shift-btn").click()

    expect(page.locator("#anyway-dialog")).to_be_visible()


def test_server_that_never_answers_is_given_up_on(page, app_url):
    page.clock.install()
    open_app(page, app_url)
    page.route("**/api/shift/active", lambda route: None)
    page.locator("#start-shift-btn").click()
    expect(page.locator("#shift-note")).to_have_text("Checking signal…")

    page.clock.run_for(10_500)

    expect(page.locator("#anyway-dialog")).to_be_visible()


@phone(320)
def test_message_fits_a_small_phone(page, app_url):
    open_app(page, app_url)
    signal_lost(page)
    page.locator("#start-shift-btn").click()

    for part in ("#anyway-text", "#anyway-confirm-btn", "#anyway-cancel-btn"):
        expect(page.locator(part)).to_be_in_viewport(ratio=1)


# Replies that are lost or can't be trusted


def test_lost_replies_count_once(app, located, app_url):  # noqa: F811
    lost = set()

    def lose_first_reply(route):
        if route.request.method != "POST" or route.request.url in lost:
            return route.continue_()
        lost.add(route.request.url)
        route.fetch()  # The server saves it
        route.abort()  # The phone never hears

    open_app(located, app_url)
    located.route("**/api/**", lose_first_reply)
    located.locator("#start-shift-btn").click()
    expect(located.locator("#log-lead-btn")).to_be_enabled()
    for _ in range(2):
        located.evaluate("catchUp()")
        located.wait_for_timeout(400)
    log_lead(located, 1)
    located.locator("#end-shift-btn").click()

    def all_sent():
        located.evaluate("catchUp()")
        return not waiting(located) and counts(app) == (1, 1, 1)

    eventually(located, all_sent, timeout=20)
    with app.app_context():
        assert (LeadLocation.query.count(), ShiftLocation.query.count()) == (1, 2)
    assert len(lost) >= 4


@pytest.mark.parametrize(
    "status, body",
    [
        (200, "<html>Sign in to this Wi-Fi</html>"),
        (200, '{"ok": true}'),
        (502, "Bad gateway"),
        (404, "<html>Not found</html>"),
        (500, '{"error": "broken"}'),
    ],
)
def test_only_the_apps_confirmation_removes_a_lead(app, page, app_url, status, body):
    start_online(app, page, app_url)
    page.route("**/api/lead/add", lambda route: route.fulfill(status=status, body=body))
    log_lead(page, 1)
    page.wait_for_timeout(300)
    assert waiting(page) == ["lead"]

    page.unroute("**/api/lead/add")
    page.evaluate("catchUp()")

    eventually(page, lambda: counts(app)[1] == 1 and not waiting(page))


def test_retries_every_30_seconds(app, page, app_url):
    page.clock.install()
    start_online(app, page, app_url)
    page.route("**/api/lead/add", lambda route: route.abort())
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")
    page.wait_for_timeout(300)
    page.unroute("**/api/lead/add")
    assert counts(app)[1] == 0

    page.clock.run_for(31_000)

    eventually(page, lambda: counts(app)[1] == 1)


def test_stuck_send_is_given_up_on_and_retried(app, page, app_url):
    page.clock.install()
    start_online(app, page, app_url)
    tries = []

    def stuck_once(route):
        tries.append(route)
        if len(tries) > 1:
            route.continue_()

    page.route("**/api/lead/add", stuck_once)
    page.locator("#log-lead-btn").click()
    eventually(page, lambda: len(tries) == 1)

    page.clock.run_for(11_000)
    page.wait_for_timeout(300)  # The abort lands
    page.clock.run_for(20_000)  # To the next retry, but not past that try's own timeout

    eventually(page, lambda: counts(app)[1] == 1)


# Closing the app


def test_closing_the_app_keeps_what_is_waiting(app, page, app_url):
    open_app(page, app_url)
    signal_lost(page)
    start_anyway(page)
    log_lead(page, 1)
    log_lead(page, 2)
    context = page.context
    page.close()

    context.set_offline(False)
    reopened = context.new_page()
    reopened.goto(app_url)

    expect(reopened.locator("#lead-count")).to_have_text("2")
    expect(reopened.locator("#end-shift-btn")).to_be_visible()
    eventually(reopened, lambda: counts(app) == (1, 2, 0) and not waiting(reopened))


def test_reopening_shows_the_shift_before_the_server_answers(app, page, app_url):
    start_online(app, page, app_url)
    page.route("**/api/shift/active", lambda route: route.abort())

    page.reload()

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#log-lead-btn")).to_be_enabled()


def test_reopening_with_an_ended_shift_waiting_does_not_bring_it_back(app, page, app_url):
    start_online(app, page, app_url)
    signal_lost(page)
    end_anyway(page)
    page.route("**/api/shift/end", lambda route: route.abort())
    signal_back(page)
    page.wait_for_timeout(500)  # WebKit reports requests cut off by leaving the page as errors

    open_app(page, app_url)

    expect(page.locator("#start-shift-btn")).to_be_visible()
    expect(page.locator("#end-shift-btn")).to_be_hidden()


# Other devices


def test_refused_start_shows_the_shift_that_is_running(app, page, app_url, make_shift, recent_start, dialogs):
    open_app(page, app_url)
    make_shift(start=recent_start, hours=None, lead_minutes=[5, 10])  # On another device

    page.locator("#start-shift-btn").click()

    expect(page.locator("#shift-note")).to_contain_text("already running")
    expect(page.locator("#lead-count")).to_have_text("2")
    log_lead(page, 3)
    eventually(page, lambda: counts(app) == (1, 3, 0))
    assert dialogs == []


def test_start_without_signal_is_kept_beside_another_running_shift(app, page, app_url, make_shift, recent_start):
    open_app(page, app_url)
    make_shift(start=recent_start, hours=None, lead_minutes=[5])
    signal_lost(page)
    start_anyway(page)
    log_lead(page, 1)

    signal_back(page)

    eventually(page, lambda: counts(app) == (2, 2, 0))
    expect(page.locator("#lead-count")).to_have_text("1")
    page.locator("#end-shift-btn").click()
    eventually(page, lambda: counts(app)[2] == 1)
    expect(page.locator("#end-shift-btn")).to_be_visible()  # The other one is still running
    expect(page.locator("#lead-count")).to_have_text("1")


def test_shift_ended_on_another_device_closes_here(app, page, app_url):
    start_online(app, page, app_url)
    with app.app_context():
        Shift.query.one().end_time = now()
        db.session.commit()

    page.evaluate("catchUp()")

    expect(page.locator("#shift-note")).to_have_text("This shift was ended on another device.")
    expect(page.locator("#log-lead-btn")).to_be_disabled()


def test_lead_tapped_before_another_device_ended_the_shift_counts(app, page, app_url):
    start_online(app, page, app_url)
    signal_lost(page)
    log_lead(page, 1)
    with app.app_context():
        Shift.query.one().end_time = now()
        db.session.commit()

    signal_back(page)

    eventually(page, lambda: counts(app) == (1, 1, 1))


def test_refused_lead_is_kept_without_blocking_the_next_shift(app, page, app_url):
    start_online(app, page, app_url)
    signal_lost(page)
    with app.app_context():
        Shift.query.one().end_time = now()
        db.session.commit()
    page.wait_for_timeout(50)
    log_lead(page, 1)

    signal_back(page)

    expect(page.locator("#send-note")).to_contain_text("The server refused 1 lead")
    assert waiting(page) == ["lead"]
    expect(page.locator("#start-shift-btn")).to_be_visible()
    page.locator("#start-shift-btn").click()
    eventually(page, lambda: counts(app)[0] == 2)
    assert waiting(page) == ["lead"]


def test_two_tabs_do_not_count_a_lead_twice(app, page, app_url):
    start_online(app, page, app_url)
    other = page.context.new_page()
    other.goto(app_url)
    expect(other.locator("#log-lead-btn")).to_be_enabled()

    log_lead(page, 1)

    expect(other.locator("#lead-count")).to_have_text("1")
    other.evaluate("catchUp()")
    eventually(page, lambda: counts(app)[1] == 1 and not waiting(page))


# Being signed out


@pytest.mark.expects_401
def test_signed_out_keeps_everything_and_sends_after_signing_in(app, page, app_url):
    app.config["APP_PASSWORD"] = PASSWORD

    def sign_in(password):
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Sign in").click()
        expect(page.locator("#timer")).to_be_visible()

    page.goto(app_url)
    sign_in(PASSWORD)
    page.wait_for_load_state("networkidle")
    signal_lost(page)
    start_anyway(page)
    log_lead(page, 1)
    end_anyway(page)
    app.config["APP_PASSWORD"] = "a different password"

    signal_back(page)

    expect(page).to_have_url(f"{app_url}/login", timeout=10_000)
    assert counts(app) == (0, 0, 0)
    sign_in("a different password")
    eventually(page, lambda: counts(app) == (1, 1, 1) and not waiting(page))


# Saving on the phone


def test_tap_that_cannot_be_saved_is_not_counted(app, page, app_url, dialogs):
    start_online(app, page, app_url)
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('full'); }; }")

    page.locator("#log-lead-btn").click()

    eventually(page, lambda: dialogs)
    assert "Couldn't save the lead" in dialogs[0]
    expect(page.locator("#lead-count")).to_have_text("0")


def test_leads_still_log_when_plotly_did_not_download(app, page, app_url):
    page.route("https://cdn.plot.ly/**", lambda route: route.fulfill(body="", content_type="text/javascript"))
    start_online(app, page, app_url)

    log_lead(page, 1)

    eventually(page, lambda: counts(app)[1] == 1)


def test_location_is_taken_at_the_tap_without_signal(app, faked, app_url):  # noqa: F811
    open_app(faked, app_url)
    signal_lost(faked)
    start_anyway(faked)
    faked.evaluate("deliverReading(40.75, -73.98, 8, 0)")
    log_lead(faked, 1)
    faked.evaluate("deliverReading(40.76, -73.98, 8, 0)")
    faked.wait_for_timeout(100)

    assert waiting(faked) == ["start", "shift-location", "lead", "lead-location"]
    signal_back(faked)
    eventually(faked, lambda: counts(app)[1] == 1 and not waiting(faked))
    with app.app_context():
        assert LeadLocation.query.one().latitude == 40.76


def test_reading_from_after_the_wait_is_not_used(app, faked, app_url):  # noqa: F811
    """A locked phone pauses the timeout, then delivers a reading from the next door."""
    start_online(app, faked, app_url)
    log_lead(faked, 1)

    faked.evaluate("deliverReading(1, 1, 5, -60000)")
    faked.wait_for_timeout(400)

    with app.app_context():
        assert LeadLocation.query.count() == 0


def test_map_waits_until_everything_is_sent(app, located, app_url, tiles):  # noqa: F811
    start_online(app, located, app_url)
    eventually(located, lambda: not waiting(located))
    located.route("**/api/shift/*/location", lambda route: route.abort())

    located.locator("#end-shift-btn").click()

    expect(located.locator("#finishing-screen")).to_be_hidden(timeout=10_000)
    expect(located.locator("#send-note")).to_contain_text("1 location waiting to send")
    located.wait_for_timeout(700)
    assert tiles == []
    with app.app_context():
        assert ShiftMap.query.count() == 0

    located.unroute("**/api/shift/*/location")
    located.evaluate("catchUp()")
    eventually(located, lambda: not waiting(located))
    located.locator("#past-shifts").scroll_into_view_if_needed()
    expect(located.locator(".shift-card-map img")).to_be_visible()


def test_map_is_drawn_again_after_a_late_location(app, located, app_url):  # noqa: F811
    start_online(app, located, app_url)
    log_lead(located, 1)
    located.locator("#end-shift-btn").click()
    image = located.locator(".shift-card-map img")
    expect(image).to_be_visible(timeout=10_000)
    first = image.get_attribute("src")
    with app.app_context():
        LeadLocation.query.delete()
        db.session.commit()
        lead_id = Lead.query.one().id
    app.test_client().post(
        f"/api/lead/{lead_id}/location",
        json={"latitude": 40.72, "longitude": -74.0, "accuracy": 9, "captured_at": 1768467900000},
    )

    located.evaluate("loadStats()")

    expect(image).not_to_have_attribute("src", first, timeout=10_000)
