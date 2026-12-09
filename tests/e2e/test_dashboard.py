from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import BASE_TIME

pytestmark = pytest.mark.e2e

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


@pytest.mark.xfail(
    raises=AssertionError,
    strict=True,
    reason="Known bug: a stub createGaugeCharts in index.html overrides the real one",
)
@pytest.mark.parametrize("gauge", GAUGES)
def test_gauge_renders_with_data(page, app_url, make_shift, gauge):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])

    page.goto(app_url)

    expect(page.locator(f"#{gauge} .main-svg").first).to_be_attached(timeout=2000)


def test_page_loads_with_no_data(page, app_url):
    page.goto(app_url)

    expect(page.locator("#total-leads")).to_have_text("0")


def test_admin_page_lists_tables(page, app_url, make_shift):
    make_shift(hours=1, lead_minutes=[5])

    page.goto(f"{app_url}/admin/db")

    expect(page.get_by_role("heading", name="shift")).to_be_visible()
    expect(page.get_by_role("heading", name="lead")).to_be_visible()
    expect(page.get_by_text("seeded lead")).to_be_visible()
