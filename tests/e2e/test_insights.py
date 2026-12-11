"""Smart insights. Most tests call buildInsights in static/js/insights.js directly with
made-up shifts, so each pattern is known. All times are UTC, and so is the browser."""

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.conftest import BASE_TIME

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.browser_context_args(timezone_id="UTC"),
]

INSIGHTS_JS = Path(__file__).parents[2] / "static" / "js" / "insights.js"
NOW = datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc)  # A Monday
GOAL = 15
CLAIMS = ("strongest", "slowest", "up from", "down from", "slow down", "pick up")


def shift(days_ago, lead_minutes, start_hour=10, hours=4):
    start = (NOW - timedelta(days=days_ago)).replace(hour=start_hour)
    return {
        "start_time": start.isoformat(),
        "duration": hours * 3600,
        "lead_times": [(start + timedelta(minutes=m)).isoformat() for m in lead_minutes],
    }


def evenly(count, hours=4):
    return [(i + 0.5) * hours * 60 / count for i in range(count)]


def weekday(days_ago):
    return (NOW - timedelta(days=days_ago)).strftime("%A")


@pytest.fixture
def insights(page):
    page.add_script_tag(path=INSIGHTS_JS)

    def build(shifts):
        return page.evaluate(
            "([shifts, now, goal]) => buildInsights(shifts, new Date(now), goal)",
            [shifts, NOW.isoformat(), GOAL],
        )

    return build


def has(lines, *parts):
    return any(all(part in line for part in parts) for line in lines)


def claims_in(result):
    lines = result["strengths"] + result["opportunities"]
    return [line for line in lines if any(claim in line for claim in CLAIMS)]


def test_placeholders_below_three_shifts(insights):
    result = insights([shift(1, evenly(10)), shift(2, evenly(10))])

    assert result["strengths"] == ["Need at least 3 shifts to generate insights"]


def test_finds_strong_and_slow_weekdays(insights):
    leads = {"Tuesday": 20, "Friday": 6}
    result = insights(
        [shift(d, evenly(leads.get(weekday(d), 12 + d % 3))) for d in range(1, 43)]
    )

    assert has(result["strengths"], "Tuesday is your strongest day", "5.0 leads/hr", "6 shifts")
    assert has(result["opportunities"], "Friday is your slowest day", "1.5 leads/hr")
    assert has(result["recommendations"], "Tuesdays")
    assert has(result["recommendations"], "Friday")


def test_finds_best_hour_from_lead_times_not_shift_starts(insights):
    # Every shift starts at 10am, but leads bunch up between 12pm and 1pm.
    minutes = [20, 50, 80, 110, 122, 128, 134, 140, 146, 152, 158, 164, 170, 176, 200, 230]
    result = insights([shift(d, minutes) for d in range(1, 21)])

    assert has(result["strengths"], "12pm to 1pm is your strongest hour", "10.0 leads/hr", "20 shifts")
    assert has(result["recommendations"], "12pm to 1pm")


def test_hours_worked_more_often_are_not_called_stronger(insights):
    # 12pm to 2pm is covered by every shift, so it has the most leads but the same pace.
    result = insights(
        [shift(d, evenly(12), start_hour=10 if d % 2 else 12) for d in range(1, 29)]
    )

    assert claims_in(result) == []


@pytest.mark.parametrize(
    "recent, before, card, word",
    [(18, 10, "strengths", "up from"), (10, 18, "opportunities", "down from")],
)
def test_finds_trend(insights, recent, before, card, word):
    result = insights(
        [shift(d, evenly((recent if d <= 13 else before) + d % 2)) for d in range(1, 28)]
    )

    assert has(result[card], "over the last two weeks", word)


def test_small_samples_are_called_early_signs(insights):
    # Three Tuesdays, far above everything else.
    result = insights(
        [shift(d, evenly(20 if weekday(d) == "Tuesday" else 9 + d % 2)) for d in range(1, 22)]
    )

    assert has(result["strengths"], "Early sign, from 3 shifts: Tuesday is your strongest day")


def test_goal_mostly_reached_is_a_strength(insights):
    result = insights([shift(d, evenly(16 if d <= 7 else 12)) for d in range(1, 11)])

    assert has(result["strengths"], "You reached 15 leads on 7 of your last 10 working days")


def test_goal_shortfall_suggests_extra_time(insights):
    result = insights([shift(d, evenly(12)) for d in range(1, 11)])

    assert has(result["opportunities"], "You reached 15 leads on 0 of your last 10", "12.0 a day")
    # Three more leads at 3 an hour.
    assert has(result["recommendations"], "about 60 more minutes a day")


def test_large_shortfall_suggests_a_smaller_step(insights):
    result = insights([shift(d, evenly(4)) for d in range(1, 11)])

    assert has(result["recommendations"], "aim for 5 a day first")


def test_goal_ignores_today(insights):
    result = insights(
        [shift(0, evenly(1, 1), start_hour=6, hours=1)]
        + [shift(d, evenly(16)) for d in range(1, 5)]
    )

    assert has(result["strengths"], "on 4 of your last 4 working days")


def test_steady_data_says_nothing_stands_out(insights):
    result = insights([shift(d, evenly(16)) for d in range(1, 29)])

    assert claims_in(result) == []
    everything = sum(result.values(), [])
    assert not has(everything, "Keep collecting data")


@pytest.mark.parametrize("lead_count", [0, 1])
def test_few_or_no_leads_give_readable_text(insights, lead_count):
    result = insights([shift(d, evenly(lead_count) if lead_count else []) for d in range(1, 6)])

    everything = " ".join(sum(result.values(), []))
    assert "NaN" not in everything and "Infinity" not in everything
    assert all(result.values())


def test_random_data_rarely_produces_a_pattern(insights):
    rng = random.Random(7)
    with_claims = 0
    for _ in range(60):
        shifts = []
        for days_ago in rng.sample(range(1, 43), rng.randint(20, 30)):
            hours = rng.triangular(3.5, 4.2, 4.0)
            count = min(int(rng.triangular(5, 21, 15)), 20)
            minutes = [rng.uniform(0, hours * 60) for _ in range(count)]
            shifts.append(shift(days_ago, minutes, start_hour=rng.randint(9, 14), hours=hours))
        with_claims += bool(claims_in(insights(shifts)))

    print(f"{with_claims} of 60 random datasets produced a pattern")
    # Four checks at 5% each should give about 11 of 60.
    assert with_claims <= 18


@pytest.mark.parametrize(
    "first, second, card, word, advice",
    [
        (10, 4, "opportunities", "slow down", "short break"),
        (4, 10, "strengths", "pick up", "before you start"),
    ],
)
def test_finds_change_within_shifts(insights, first, second, card, word, advice):
    minutes = evenly(first, 2) + [120 + m for m in evenly(second, 2)]
    # Varied start times, so this is about time into the shift and not the clock.
    result = insights([shift(d, minutes, start_hour=8 + d % 6) for d in range(1, 21)])

    rates = f"{first / 2:.1f} leads/hr in the first half, {second / 2:.1f} leads/hr in the second"
    assert has(result[card], word, rates, "20 shifts")
    assert has(result["recommendations"], advice)


@pytest.fixture
def today(page):
    page.add_script_tag(path=INSIGHTS_JS)

    def build(leads, hours, shifts=(), earlier_leads=0, now=NOW.replace(hour=12), active=True):
        return page.evaluate(
            "([today, shifts, now, goal]) => buildTodayInsight(today, shifts, new Date(now), goal)",
            [
                {
                    "active": active,
                    "leads": leads + earlier_leads,
                    "shiftLeads": leads,
                    "shiftSeconds": hours * 3600,
                },
                list(shifts),
                now.isoformat(),
                GOAL,
            ],
        )

    return build


# Four-hour shifts at 4 leads an hour.
USUAL = [shift(d, evenly(16)) for d in range(1, 11)]


def test_today_is_hidden_without_active_shift(today):
    assert today(0, 0, USUAL, active=False) is None


def test_today_predicts_when_goal_is_reached(today):
    text = today(8, 2, USUAL)

    assert "8 leads so far today" in text
    assert "(4.0 leads/hr), you'd reach 15 in about 1 hr 45 min, around 1:45pm." in text
    assert "longer than" not in text


def test_today_leans_on_usual_pace_early_on(today):
    # Three leads in six minutes is 30 an hour, but that won't last.
    assert "(6.4 leads/hr)" in today(3, 0.1, USUAL)


def test_today_says_when_goal_needs_a_longer_shift(today):
    # (2 + 4) / (2 + 1) = 2 an hour, so 13 more leads take 6.5 hours.
    text = today(2, 2, USUAL)

    assert "in about 6 hr 30 min, around 6:30pm" in text
    assert "about 4 hr 30 min longer than your usual shift" in text


def test_today_counts_earlier_shifts_towards_goal(today):
    assert "in about 45 min" in today(4, 1, USUAL, earlier_leads=8)


def test_today_goal_reached(today):
    assert today(16, 3, USUAL) == "You've reached your goal of 15, with 16 leads so far today."


def test_today_unlikely_before_midnight(today):
    assert "unlikely to reach 15 today" in today(2, 1, USUAL, now=NOW.replace(hour=22))


def test_today_without_history(today):
    assert "Too early to say" in today(2, 0.2)
    assert "Going by this shift (4.0 leads/hr)" in today(4, 1)


def test_dashboard_today_line_follows_the_shift(page, app_url, dialogs):
    page.goto(app_url)
    line = page.locator("#today-insight")
    expect(line).to_be_hidden()

    page.locator("#start-shift-btn").click()
    expect(page.locator("#log-lead-btn")).to_be_enabled()
    page.locator("#log-lead-btn").click()
    expect(line).to_contain_text("1 lead so far today")

    page.locator("#end-shift-btn").click()
    expect(line).to_be_hidden()


def test_dashboard_shows_insights(page, app_url, make_shift):
    page.clock.set_fixed_time(datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc))
    for days in range(1, 11):
        make_shift(start=BASE_TIME - timedelta(days=days), hours=4, lead_minutes=evenly(12))

    page.goto(app_url)

    expect(page.locator("#opportunity-insights")).to_contain_text("0 of your last 10 working days")
    expect(page.locator("#recommendations")).to_contain_text("60 more minutes a day")
    expect(page.locator("#strength-insights li")).not_to_have_count(0)
