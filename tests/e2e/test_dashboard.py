from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect

from tests.conftest import BASE_TIME

pytestmark = pytest.mark.e2e

# Same day as BASE_TIME, for tests that fix the browser's clock.
TODAY_NOON_UTC = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)

CHARTS = [
    "time-chart",
    "day-chart",
    "trend-chart",
    "comparison-chart",
    "calendar-heatmap",
]
GAUGES = ["goal-gauge", "efficiency-gauge"]


def test_summary_cards_show_stats(page, app_url, make_shift):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])
    make_shift(start=BASE_TIME + timedelta(days=1), hours=1, lead_minutes=[5, 15])

    page.goto(app_url)

    expect(page.locator("#total-leads")).to_have_text("6")
    expect(page.locator("#avg-leads")).to_have_text("3.0")
    expect(page.locator("#avg-time")).to_have_text("30 min")


@pytest.mark.parametrize("chart", CHARTS)
def test_chart_renders_with_data(page, app_url, make_shift, chart):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])

    page.goto(app_url)

    expect(page.locator(f"#{chart} .main-svg").first).to_be_attached()


@pytest.mark.parametrize("gauge", GAUGES)
def test_gauge_renders_with_data(page, app_url, make_shift, gauge):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])

    page.goto(app_url)

    expect(page.locator(f"#{gauge} .main-svg").first).to_be_attached()


def test_page_loads_with_no_data(page, app_url):
    page.goto(app_url)

    expect(page.locator("#total-leads")).to_have_text("0")


def test_admin_page_lists_tables(page, app_url, make_shift):
    make_shift(hours=1, lead_minutes=[5])

    page.goto(f"{app_url}/admin/db")

    expect(page.get_by_role("heading", name="shift")).to_be_visible()
    expect(page.get_by_role("heading", name="lead")).to_be_visible()
    expect(page.get_by_text("seeded lead")).to_be_visible()


def number_in(page, gauge):
    return float(page.locator(f"#{gauge} .number").text_content())


@pytest.mark.browser_context_args(timezone_id="UTC")
def test_goal_gauge_counts_todays_completed_shifts(page, app_url, make_shift):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    make_shift(start=BASE_TIME, hours=1, lead_minutes=[5, 10])
    make_shift(start=BASE_TIME - timedelta(days=1), hours=1, lead_minutes=[5, 10, 15])

    page.goto(app_url)

    expect(page.locator("#goal-gauge .number")).to_have_text("2")
    expect(page.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_evening_shift_counts_as_today_in_local_time(page, app_url, make_shift):
    # 19:30 on Jan 15 in New York, which is already Jan 16 in UTC.
    page.clock.set_fixed_time(datetime(2026, 1, 16, 1, 0, tzinfo=timezone.utc))
    make_shift(start=datetime(2026, 1, 16, 0, 30), hours=0.25, lead_minutes=[5, 10])

    page.goto(app_url)

    expect(page.locator("#daily-progress-text")).to_have_text("2/15 Leads (13%)")


@pytest.mark.browser_context_args(timezone_id="UTC")
def test_efficiency_shows_todays_rate_without_active_shift(page, app_url, make_shift):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    make_shift(start=BASE_TIME, hours=0.5, lead_minutes=[5, 10])

    page.goto(app_url)

    expect(page.locator("#efficiency-gauge .number")).to_have_text("4")


def test_efficiency_shows_active_shift_rate(page, app_url, make_shift, recent_start):
    make_shift(start=recent_start, hours=None, lead_minutes=[5, 10, 15])

    page.goto(app_url)

    expect(page.locator("#end-shift-btn")).to_be_visible()
    expect(page.locator("#efficiency-gauge .number")).not_to_have_text("0")
    assert number_in(page, "efficiency-gauge") == pytest.approx(3, abs=0.2)


@pytest.mark.browser_context_args(timezone_id="UTC")
def test_personal_best_ignores_very_short_shifts(page, app_url, make_shift):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    make_shift(start=BASE_TIME - timedelta(days=1), hours=1, lead_minutes=[5, 10])
    # Five leads in one minute would otherwise count as 300 leads/hour.
    make_shift(
        start=BASE_TIME + timedelta(days=1), hours=1 / 60, lead_minutes=[0, 0, 0, 0, 0]
    )

    page.goto(app_url)

    # Nothing today, so the gauge reads 0 against a best of 2 leads/hour.
    expect(page.locator("#efficiency-gauge .delta")).to_have_text("▼−2")


def chart_data(page, chart):
    return page.evaluate(
        "chart => { const t = document.getElementById(chart).data[0]; return [t.x, t.y]; }",
        chart,
    )


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_hourly_chart_uses_local_time(page, app_url, make_shift):
    # 09:10 and 10:30 UTC are 04:10 and 05:30 in New York in January.
    make_shift(hours=2, lead_minutes=[10, 90])

    page.goto(app_url)
    expect(page.locator("#time-chart .main-svg").first).to_be_attached()

    hours, counts = chart_data(page, "time-chart")
    by_hour = dict(zip(hours, counts))
    assert by_hour["4:00"] == 1
    assert by_hour["5:00"] == 1
    assert sum(counts) == 2


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_day_chart_uses_local_day(page, app_url, make_shift):
    # Friday 00:30 UTC is still Thursday evening in New York.
    make_shift(start=datetime(2026, 1, 16, 0, 30), hours=0.25, lead_minutes=[5, 10])

    page.goto(app_url)
    expect(page.locator("#day-chart .main-svg").first).to_be_attached()

    days, counts = chart_data(page, "day-chart")
    assert dict(zip(days, counts))["Thursday"] == 2


def add_days(make_shift, *days_before_today):
    for days in days_before_today:
        make_shift(start=BASE_TIME - timedelta(days=days), hours=1, lead_minutes=[5])


def expect_streaks(page, current, best):
    expect(page.locator("#current-streak")).to_have_text(str(current))
    expect(page.locator("#best-streak")).to_have_text(str(best))


@pytest.mark.browser_context_args(timezone_id="UTC")
@pytest.mark.parametrize(
    "days_before_today, current, best",
    [
        pytest.param((), 0, 0, id="no shifts"),
        pytest.param((2, 1, 0), 3, 3, id="ending today"),
        pytest.param((3, 2, 1), 3, 3, id="ending yesterday still counts"),
        pytest.param((5, 4, 3), 0, 3, id="old streak has ended"),
        pytest.param((9, 8, 7, 1, 0), 2, 3, id="current shorter than best"),
        pytest.param((3, 1, 0), 2, 2, id="gap resets the run"),
    ],
)
def test_streaks(page, app_url, make_shift, days_before_today, current, best):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    add_days(make_shift, *days_before_today)

    page.goto(app_url)

    expect_streaks(page, current, best)


@pytest.mark.browser_context_args(timezone_id="UTC")
def test_streak_ignores_days_without_leads(page, app_url, make_shift):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    add_days(make_shift, 2)
    make_shift(start=BASE_TIME - timedelta(days=1), hours=1)

    page.goto(app_url)

    expect_streaks(page, 0, 1)


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_streak_groups_shifts_by_local_day(page, app_url, make_shift):
    # Different UTC days, but both on the evening of Jan 15 in New York.
    page.clock.set_fixed_time(datetime(2026, 1, 16, 1, 0, tzinfo=timezone.utc))
    make_shift(start=datetime(2026, 1, 15, 23, 0), hours=0.5, lead_minutes=[5])
    make_shift(start=datetime(2026, 1, 16, 0, 30), hours=0.25, lead_minutes=[5])

    page.goto(app_url)

    expect_streaks(page, 1, 1)


@pytest.mark.browser_context_args(timezone_id="UTC")
def test_streak_grows_when_first_lead_of_day_is_logged(page, app_url, make_shift):
    page.clock.set_fixed_time(TODAY_NOON_UTC)
    add_days(make_shift, 1)
    page.goto(app_url)
    expect_streaks(page, 1, 1)

    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    expect_streaks(page, 1, 1)
    page.locator("#log-lead-btn").click()

    expect_streaks(page, 2, 2)


@pytest.mark.browser_context_args(
    viewport={"width": 393, "height": 659}, is_mobile=True, has_touch=True
)
def test_page_fits_a_phone_screen(page, app_url, make_shift):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])

    page.goto(app_url)
    expect(page.locator("#calendar-heatmap .main-svg").first).to_be_attached()

    assert page.evaluate("document.documentElement.scrollWidth") == 393
