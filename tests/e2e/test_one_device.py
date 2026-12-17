"""A shift only works on the device that started it."""

import pytest
from playwright.sync_api import expect

from models import Lead, Shift
from tests.e2e.test_dashboard import phone
from tests.e2e.test_lead_location import log_lead
from tests.e2e.test_no_signal import confirm, counts, eventually, open_app, signal_back, signal_lost, start_online

pytestmark = [pytest.mark.e2e, pytest.mark.expects_failed_requests]


def end_from_elsewhere(app):
    with app.app_context():
        shift_id = Shift.query.one().id
    assert app.test_client().post(f"/api/shift/{shift_id}/end-from-elsewhere", json={"confirm": True}).status_code == 200


def saved_end(app):
    with app.app_context():
        return Shift.query.one().end_time


# On another device


def test_it_only_shows_that_a_shift_is_running(page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None, lead_minutes=[5, 10])

    open_app(page, app_url)

    expect(page.locator("#other-shift")).to_contain_text("A shift is running on another device since")
    expect(page.locator("#other-shift")).to_contain_text("with 2 leads")
    expect(page.locator("#end-shift-btn")).to_be_hidden()
    expect(page.locator("#log-lead-btn")).to_be_disabled()
    expect(page.locator("#lead-count")).to_have_text("0")
    expect(page.locator("#timer")).to_have_text("00:00:00")


def test_it_cannot_start_another_with_signal(app, page, app_url, make_shift, recent_start, dialogs):
    open_app(page, app_url)
    make_shift(start=recent_start, hours=None)  # Since the page loaded

    page.locator("#start-shift-btn").click()

    expect(page.locator("#shift-note")).to_have_text("A new shift wasn't started.")
    expect(page.locator("#other-shift")).to_be_visible()
    expect(page.locator("#log-lead-btn")).to_be_disabled()
    assert counts(app) == (1, 0, 0)
    assert dialogs == []


def test_started_without_signal_both_are_kept_each_on_its_own(app, page, app_url, make_shift, recent_start):
    open_app(page, app_url)
    make_shift(start=recent_start, hours=None, lead_minutes=[5])
    signal_lost(page)
    page.locator("#start-shift-btn").click()
    confirm(page, "Start anyway")
    log_lead(page, 1)

    signal_back(page)

    eventually(page, lambda: counts(app) == (2, 2, 0))
    expect(page.locator("#lead-count")).to_have_text("1")
    expect(page.locator("#other-shift")).to_be_hidden()
    expect(page.locator("#end-shift-btn")).to_be_enabled()
    page.locator("#end-shift-btn").click()
    eventually(page, lambda: counts(app)[2] == 1)
    expect(page.locator("#other-shift")).to_be_visible(timeout=10_000)
    expect(page.locator("#end-shift-btn")).to_be_hidden()


def test_end_it_from_here(app, page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None, lead_minutes=[5])
    open_app(page, app_url)

    page.locator("#end-elsewhere-btn").click()
    expect(page.locator("#anyway-text")).to_contain_text("Only do this if that device can't end it")
    page.wait_for_timeout(600)
    page.locator("#anyway-confirm-btn").click()

    expect(page.locator("#other-shift")).to_be_hidden()
    expect(page.locator("#shift-note")).to_have_text("The other device's shift was ended from here.")
    expect(page.locator(".shift-card-leads")).to_have_text("1 lead")
    assert saved_end(app) is not None


def test_cancelling_end_it_from_here(app, page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None)
    open_app(page, app_url)

    page.locator("#end-elsewhere-btn").click()
    page.get_by_role("button", name="Cancel").click()

    expect(page.locator("#anyway-dialog")).to_be_hidden()
    expect(page.locator("#other-shift")).to_be_visible()
    assert saved_end(app) is None


def test_end_it_from_here_needs_signal(app, page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None)
    open_app(page, app_url)
    signal_lost(page)

    page.locator("#end-elsewhere-btn").click()
    page.wait_for_timeout(600)
    page.locator("#anyway-confirm-btn").click()

    expect(page.locator("#shift-note")).to_contain_text("Couldn't end the other device's shift")
    assert saved_end(app) is None


@phone(320)
def test_the_notice_and_question_fit_a_small_phone(page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None, lead_minutes=[5])
    open_app(page, app_url)
    assert page.evaluate("document.documentElement.scrollWidth") == 320

    page.locator("#end-elsewhere-btn").click()

    for part in ("#anyway-text", "#anyway-confirm-btn", "#anyway-cancel-btn"):
        expect(page.locator(part)).to_be_in_viewport(ratio=1)


# On the device that started it


def test_a_second_device_cannot_join(app, page, app_url, browser):
    start_online(app, page, app_url)
    context = browser.new_context()
    context.route("https://cdn.**", lambda route: route.fulfill(body="", content_type="text/javascript"))
    other = context.new_page()

    open_app(other, app_url)

    expect(other.locator("#other-shift")).to_be_visible()
    expect(other.locator("#log-lead-btn")).to_be_disabled()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    expect(page.locator("#other-shift")).to_be_hidden()
    context.close()


def test_it_gets_its_shift_back_if_its_copy_is_lost(app, page, app_url):
    start_online(app, page, app_url)
    log_lead(page, 1)
    eventually(page, lambda: counts(app)[1] == 1)
    page.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('shift:')).forEach(k => localStorage.removeItem(k))")

    page.reload()

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#lead-count")).to_have_text("1")
    log_lead(page, 2)
    eventually(page, lambda: counts(app) == (1, 2, 0))


def test_signing_in_again_keeps_the_shift(app, page, app_url):
    start_online(app, page, app_url)
    page.context.clear_cookies()

    page.reload()

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#other-shift")).to_be_hidden()


def test_ended_from_elsewhere_it_closes(app, page, app_url):
    start_online(app, page, app_url)
    end_from_elsewhere(app)

    page.evaluate("catchUp()")

    expect(page.locator("#shift-note")).to_have_text("This shift was ended from another device.")
    expect(page.locator("#log-lead-btn")).to_be_disabled()


def test_a_tap_before_it_hears_of_that_end_still_counts(app, page, app_url):
    start_online(app, page, app_url)
    end_from_elsewhere(app)
    ended_elsewhere = saved_end(app)
    page.wait_for_timeout(100)

    log_lead(page, 1)

    eventually(page, lambda: counts(app) == (1, 1, 1))
    expect(page.locator("#send-note")).to_be_empty()
    with app.app_context():
        assert Shift.query.one().end_time == Lead.query.one().timestamp > ended_elsewhere


def test_its_own_end_without_signal_replaces_one_from_elsewhere(app, page, app_url):
    start_online(app, page, app_url)
    signal_lost(page)
    end_from_elsewhere(app)
    ended_elsewhere = saved_end(app)
    page.wait_for_timeout(1500)
    expect(page.locator("#end-shift-btn")).to_be_enabled()
    page.locator("#end-shift-btn").click()
    confirm(page, "End anyway")

    signal_back(page)

    eventually(page, lambda: saved_end(app) > ended_elsewhere)
