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


def test_log_lead_is_grey_until_a_shift_is_running(page, app_url):
    # Bootstrap only fades it, which is too close to the working blue to tell apart
    page.goto(app_url)
    button = page.locator("#log-lead-btn")

    expect(button).to_be_disabled()
    expect(button).to_have_css("background-color", "rgb(206, 212, 218)")
    expect(button).to_have_css("opacity", "1")

    page.locator("#start-shift-btn").click()

    expect(button).to_be_enabled()
    expect(button).to_have_css("background-color", "rgb(13, 110, 253)")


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


def test_efficiency_shows_active_shift_rate(page, app_url, own_device, make_shift, recent_start):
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


def phone(width):
    return pytest.mark.browser_context_args(
        viewport={"width": width, "height": 659},
        is_mobile=True,
        has_touch=True,
        timezone_id="UTC",
    )


@pytest.fixture
def phone_page(page, app_url, make_shift):
    """The dashboard with a month of shifts, at whatever size the test asks for."""
    for days in range(1, 29):
        make_shift(
            start=BASE_TIME - timedelta(days=days, hours=days % 5),
            hours=8,
            lead_minutes=range(10, 480, 30 + days),
        )
    page.goto(app_url)
    expect(page.locator("#calendar-heatmap .main-svg").first).to_be_attached()
    expect(page.locator("#efficiency-gauge .main-svg").first).to_be_attached()
    return page


def check_phone_layout(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    expect(page.locator(".modebar-btn")).to_have_count(0)
    for chart in CHARTS:
        labels = page.locator(f"#{chart} .xaxislayer-above text").evaluate_all(
            "all => all.map(e => e.getBoundingClientRect()).map(r => [r.left, r.right])"
        )
        assert len(labels) >= 2, chart
        labels.sort()
        for (_, right), (left, _) in zip(labels, labels[1:]):
            assert right < left, f"{chart} labels overlap"
        assert labels[0][0] >= 0 and labels[-1][1] <= width, chart


@phone(393)
def test_charts_fit_a_phone_screen(phone_page):
    check_phone_layout(phone_page, 393)


@phone(320)
def test_charts_fit_a_small_phone_screen(phone_page):
    check_phone_layout(phone_page, 320)


@phone(393)
@pytest.mark.parametrize("chart", CHARTS + GAUGES)
def test_swiping_over_a_chart_scrolls_the_page(phone_page, chart):
    page = phone_page
    page.locator(f"#{chart}").evaluate(
        "e => e.scrollIntoView({block: 'center', behavior: 'instant'})"
    )
    box = page.locator(f"#{chart}").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    before = page.evaluate("scrollY")

    # Swipe down, which scrolls back up, so the last chart has room to move too.
    touch = page.context.new_cdp_session(page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        touch.send(
            "Input.dispatchTouchEvent",
            {"type": "touchMove", "touchPoints": [{"x": x, "y": y + 12 * step}]},
        )
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    page.wait_for_function("before => before - scrollY > 50", arg=before, timeout=3000)


def test_current_pace_appears_once_and_keeps_its_unit(page, app_url, make_shift, recent_start, own_device):
    make_shift(start=recent_start, hours=None, lead_minutes=[5, 10, 15])

    page.goto(app_url)

    pace = page.locator("[id=current-pace]")
    expect(pace).to_have_count(1)
    expect(pace).to_contain_text("min/lead")
    # The 30-second refresh calls updatePaceDisplay. Read it before the timer rewrites it.
    refreshed = page.evaluate(
        "() => { updatePaceDisplay(3, 3600); return document.getElementById('current-pace').textContent; }"
    )
    assert refreshed == "20.0 min/lead"


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_heatmap_leaves_days_off_blank_and_darkens_with_leads(page, app_url, make_shift):
    # Spans the clocks going back on Nov 1, with one day off and one day without leads.
    make_shift(start=datetime(2026, 11, 3, 15, 0), hours=2, lead_minutes=[10, 20, 30])
    make_shift(start=datetime(2026, 10, 31, 15, 0), hours=2, lead_minutes=[10])
    make_shift(start=datetime(2026, 11, 1, 15, 0), hours=2)

    page.goto(app_url)
    expect(page.locator("#calendar-heatmap .main-svg").first).to_be_attached()

    dates, values, scale = page.evaluate(
        "() => { const t = document.getElementById('calendar-heatmap').data[0];"
        " return [t.x, t.z[0], t.colorscale]; }"
    )
    assert dates == ["2026-10-31", "2026-11-01", "2026-11-02", "2026-11-03"]
    assert values == [1, 0, None, 3]
    # The range Plotly really used, which is not always the one asked for
    assert page.evaluate(
        "() => { const t = document.getElementById('calendar-heatmap')._fullData[0];"
        " return [t.zmin, t.zmax]; }"
    ) == [0, 3]
    brightness = [sum(bytes.fromhex(color[1:])) for _, color in scale]
    assert brightness == sorted(brightness, reverse=True)
