import pytest
from playwright.sync_api import expect

from models import Lead, Shift
from tests.e2e.test_lead_location import wait_for

pytestmark = pytest.mark.e2e

COOLDOWN_MS = 500


def lead_count(app):
    with app.app_context():
        return Lead.query.count()


def start_shift(page, app_url):
    page.goto(app_url)
    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()


def test_before_a_shift_only_start_is_available(page, app_url):
    page.goto(app_url)

    expect(page.locator("#start-shift-btn")).to_be_visible()
    expect(page.locator("#end-shift-btn")).to_be_hidden()
    expect(page.locator("#log-lead-btn")).to_be_disabled()
    expect(page.locator("#timer")).to_have_text("00:00:00")


def test_starting_a_shift_enables_logging_and_runs_timer(app, page, app_url):
    start_shift(page, app_url)

    expect(page.locator("#start-shift-btn")).to_be_hidden()
    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#timer")).not_to_have_text("00:00:00", timeout=3000)
    with app.app_context():
        wait_for(lambda: Shift.query.filter_by(end_time=None).count() == 1)


def test_logging_a_lead_updates_counter_and_saves(app, page, app_url):
    start_shift(page, app_url)

    page.locator("#log-lead-btn").click()

    expect(page.locator("#lead-count")).to_have_text("1")
    wait_for(lambda: lead_count(app) == 1)  # Sent in the background


def test_double_click_logs_one_lead(app, page, app_url):
    start_shift(page, app_url)

    page.locator("#log-lead-btn").dblclick()
    page.wait_for_timeout(300)

    expect(page.locator("#lead-count")).to_have_text("1")
    wait_for(lambda: lead_count(app) == 1)  # Sent in the background


def test_slow_double_click_logs_one_lead(app, page, app_url):
    # A local request finishes well inside this gap, so only the cooldown stops it.
    start_shift(page, app_url)
    button = page.locator("#log-lead-btn")

    button.click()
    page.wait_for_timeout(160)
    button.click()
    page.wait_for_timeout(300)

    expect(page.locator("#lead-count")).to_have_text("1")
    wait_for(lambda: lead_count(app) == 1)  # Sent in the background


def test_separate_clicks_log_separate_leads(app, page, app_url):
    start_shift(page, app_url)
    button = page.locator("#log-lead-btn")

    button.click()
    expect(page.locator("#lead-count")).to_have_text("1")
    page.wait_for_timeout(COOLDOWN_MS + 100)
    button.click()

    expect(page.locator("#lead-count")).to_have_text("2")
    wait_for(lambda: lead_count(app) == 2)


def test_ending_a_shift_reports_leads_and_resets(app, page, app_url, dialogs):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")

    page.locator("#end-shift-btn").click()

    expect(page.locator("#start-shift-btn")).to_be_visible()
    expect(page.locator("#end-shift-btn")).to_be_hidden()
    expect(page.locator("#log-lead-btn")).to_be_disabled()
    expect(page.locator("#lead-count")).to_have_text("0")
    expect(page.locator("#timer")).to_have_text("00:00:00")
    expect(page.locator("#total-leads")).to_have_text("1")
    expect(page.locator("#shift-note")).to_have_text("Shift ended. You logged 1 lead.")
    assert dialogs == []
    with app.app_context():
        assert Shift.query.filter_by(end_time=None).count() == 0


def test_starting_again_clears_the_ended_message(page, app_url):
    start_shift(page, app_url)
    page.locator("#end-shift-btn").click()
    expect(page.locator("#shift-note")).to_have_text("Shift ended. You logged 0 leads.")

    page.locator("#start-shift-btn").click()

    expect(page.locator("#end-shift-btn")).to_be_enabled()
    expect(page.locator("#shift-note")).to_be_empty()


@pytest.mark.parametrize("gap_ms", [0, 50, 160, 400])
def test_double_tap_on_end_does_not_start_a_new_shift(app, page, app_url, dialogs, gap_ms):
    start_shift(page, app_url)
    expect(page.locator("#end-shift-btn")).to_be_enabled()  # It's off briefly after starting
    box = page.locator("#end-shift-btn").bounding_box()
    spot = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    page.mouse.click(*spot)
    page.wait_for_timeout(gap_ms)
    page.mouse.click(*spot)  # By now Start Shift may be under the finger

    expect(page.locator("#start-shift-btn")).to_be_visible()  # Ending checks for signal first
    expect(page.locator("#start-shift-btn")).to_be_enabled()
    with app.app_context():
        assert Shift.query.count() == 1
        assert Shift.query.one().end_time is not None
    assert dialogs == []


@pytest.mark.parametrize("gap_ms", [0, 50, 160, 400])
def test_double_tap_on_start_does_not_end_the_shift(app, page, app_url, gap_ms):
    page.goto(app_url)
    page.wait_for_load_state("networkidle")
    box = page.locator("#start-shift-btn").bounding_box()
    spot = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    page.mouse.click(*spot)
    page.wait_for_timeout(gap_ms)
    page.mouse.click(*spot)  # By now End Shift may be under the finger

    page.wait_for_timeout(1500)
    expect(page.locator("#end-shift-btn")).to_be_enabled()
    with app.app_context():
        assert Shift.query.count() == 1
        assert Shift.query.one().end_time is None


def test_next_shift_can_be_ended_while_stats_are_still_loading(page, app_url):
    start_shift(page, app_url)
    page.wait_for_load_state("networkidle")
    page.route("**/api/stats", lambda route: None)  # Never answered, as on a weak signal

    page.locator("#end-shift-btn").click()
    page.locator("#start-shift-btn").click()

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#end-shift-btn")).to_be_enabled()


def test_reloading_restores_active_shift(page, app_url):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")

    page.reload()

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#start-shift-btn")).to_be_hidden()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    expect(page.locator("#lead-count")).to_have_text("1")
    expect(page.locator("#timer")).not_to_have_text("00:00:00")


def test_ending_a_restored_shift_works(app, page, app_url, dialogs):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")
    page.reload()
    expect(page.locator("#end-shift-btn")).to_be_visible()

    page.locator("#end-shift-btn").click()

    expect(page.locator("#start-shift-btn")).to_be_visible()
    expect(page.locator("#shift-note")).to_have_text("Shift ended. You logged 1 lead.")
    assert dialogs == []


def test_daily_progress_counts_leads_after_reload(page, app_url):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")

    page.reload()

    expect(page.locator("#daily-progress-text")).to_have_text("1/15 Leads (7%)")


def test_daily_progress_updates_when_lead_logged(page, app_url):
    start_shift(page, app_url)

    page.locator("#log-lead-btn").click()

    expect(page.locator("#daily-progress-text")).to_have_text("1/15 Leads (7%)")


def test_daily_progress_keeps_counting_after_reload(page, app_url):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")
    page.reload()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    expect(page.locator("#lead-count")).to_have_text("1")

    page.locator("#log-lead-btn").click()

    expect(page.locator("#lead-count")).to_have_text("2")
    expect(page.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")


def test_goal_gauge_updates_when_lead_logged(page, app_url):
    start_shift(page, app_url)

    page.locator("#log-lead-btn").click()

    expect(page.locator("#goal-gauge .number")).to_have_text("1")


def test_efficiency_ignores_first_minutes_of_shift(page, app_url):
    start_shift(page, app_url)

    page.locator("#log-lead-btn").click()

    expect(page.locator("#goal-gauge .number")).to_have_text("1")
    expect(page.locator("#efficiency-gauge .number")).to_have_text("0")


def test_daily_progress_keeps_todays_total_across_shifts(page, app_url, dialogs):
    start_shift(page, app_url)
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")
    page.locator("#end-shift-btn").click()
    expect(page.locator("#start-shift-btn")).to_be_visible()

    expect(page.locator("#daily-progress-text")).to_have_text("1/15 Leads (7%)")

    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    expect(page.locator("#daily-progress-text")).to_have_text("1/15 Leads (7%)")
    page.wait_for_timeout(COOLDOWN_MS + 100)
    page.locator("#log-lead-btn").click()

    expect(page.locator("#lead-count")).to_have_text("1")
    expect(page.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")
    expect(page.locator("#goal-gauge .number")).to_have_text("2")


def test_timer_runs_at_normal_speed_after_reload(page, app_url, own_device, make_shift, recent_start):
    make_shift(start=recent_start, hours=None, lead_minutes=[5])
    page.goto(app_url)
    expect(page.locator("#end-shift-btn")).to_be_visible()
    page.wait_for_timeout(1000)  # Let both load-time checks finish

    before = page.evaluate("[seconds, performance.now()]")
    page.wait_for_timeout(4000)
    after = page.evaluate("[seconds, performance.now()]")

    real_seconds = (after[1] - before[1]) / 1000
    assert abs((after[0] - before[0]) - real_seconds) <= 1.5


def test_timer_shows_every_second_when_a_redraw_holds_it_up(page, app_url):
    page.goto(app_url)
    page.wait_for_load_state("networkidle")

    shown = page.evaluate(
        """async () => {
            const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
            const shown = [];
            new MutationObserver(() => {
                if (shown.at(-1) !== timerDisplay.textContent) shown.push(timerDisplay.textContent);
            }).observe(timerDisplay, { childList: true });

            const from = Date.now() - 10950; // Opened late in a second, as after a reload
            startTimer(from);
            await wait(from + 12900 - Date.now());
            while (Date.now() < from + 13300); // Busy, like redrawing the charts on a slow phone
            await wait(from + 14500 - Date.now());
            stopTimer();
            return shown;
        }"""
    )

    assert shown == ["00:00:10", "00:00:11", "00:00:12", "00:00:13", "00:00:14"]


def test_timer_stops_after_returning_to_the_app(page, app_url):
    start_shift(page, app_url)
    page.evaluate("() => { onReturn(); onReturn(); }")  # Each one ticks straight away

    page.locator("#end-shift-btn").click()

    expect(page.locator("#start-shift-btn")).to_be_visible()
    page.wait_for_timeout(1500)
    expect(page.locator("#timer")).to_have_text("00:00:00")
