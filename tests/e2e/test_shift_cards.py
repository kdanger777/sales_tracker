from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect

from tests.conftest import BASE_TIME
from tests.e2e.test_dashboard import phone

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.browser_context_args(timezone_id="UTC"),
]

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def open_cards(page, app_url):
    def _open():
        page.clock.set_fixed_time(NOW)
        page.goto(app_url)
        expect(page.locator(".shift-card").first).to_be_visible()
        return page.locator(".shift-card")

    return _open


def stats_on(card):
    names = card.locator("dt").all_text_contents()
    return dict(zip(names, card.locator("dd").all_text_contents()))


def expect_at_card(page, index):
    """Waits for the deck to settle with this card at its left edge."""
    page.wait_for_function(
        """index => {
            const deck = document.getElementById('shift-deck');
            const step = deck.children[1].offsetLeft - deck.children[0].offsetLeft;
            return Math.abs(deck.scrollLeft - index * step) < 2;
        }""",
        arg=index,
        timeout=5000,
    )


def test_card_shows_the_shift(open_cards, make_shift):
    make_shift(hours=4, lead_minutes=[9, 40, 65, 70, 100, 230])
    make_shift(start=BASE_TIME - timedelta(days=1), hours=2, lead_minutes=[10, 20])

    card = open_cards().first

    expect(card.locator(".shift-card-front")).to_contain_text("Thu, Jan 15")
    expect(card.locator(".shift-card-front")).to_contain_text("No. 2")
    expect(card.locator(".shift-card-leads")).to_have_text("6 leads")
    expect(card.locator(".shift-card-pace")).to_have_text("4h 0m · 1.5 leads/hr")
    assert stats_on(card) == {
        "Shift window": "9:00 AM to 1:00 PM",
        "Avg. time per lead": "40 min",
        "Time to first lead": "9 min",
        "Max gap between leads": "2h 10m",
        "Vs. your average": "+2.0 leads",
        "Leads rank": "#1 of 2",
        "Peak hour": "10 AM · 3 leads",
    }
    assert card.locator(".shift-card-hour-count").all_text_contents() == ["2", "3", "", "1"]
    assert card.locator(".shift-card-hour-label").all_text_contents() == ["9 AM", "10 AM", "11 AM", "12 PM"]
    expect(card.locator(".shift-card-bar.peak")).to_have_count(1)


def test_cards_are_newest_first_and_leave_out_the_active_shift(open_cards, make_shift):
    make_shift(start=BASE_TIME, hours=1)
    make_shift(start=BASE_TIME - timedelta(days=40), hours=1)  # Added later, but older
    make_shift(start=BASE_TIME + timedelta(days=1), hours=1)
    make_shift(start=BASE_TIME + timedelta(days=5), hours=None)

    cards = open_cards().locator(".shift-card-front .shift-card-heading")
    assert cards.all_text_contents() == ["Fri, Jan 16No. 3", "Thu, Jan 15No. 2", "Sat, Dec 6, 2025No. 1"]


def test_stats_a_shift_cannot_support_are_left_out(open_cards, make_shift):
    make_shift(start=BASE_TIME, hours=1, lead_minutes=[30])
    cards = open_cards()
    assert stats_on(cards.first) == {
        "Shift window": "9:00 AM to 10:00 AM",
        "Avg. time per lead": "1h 0m",
        "Time to first lead": "30 min",
    }


def test_shift_without_leads(open_cards, make_shift):
    make_shift(start=BASE_TIME, hours=1)
    make_shift(start=BASE_TIME - timedelta(days=1), hours=1, lead_minutes=[5, 10])

    card = open_cards().first

    expect(card.locator(".shift-card-leads")).to_have_text("0 leads")
    assert stats_on(card) == {
        "Shift window": "9:00 AM to 10:00 AM",
        "Vs. your average": "-1.0 leads",
        "Leads rank": "#2 of 2",
    }
    expect(card.locator(".shift-card-hours")).to_have_count(0)


def test_rate_is_left_out_under_five_minutes(open_cards, make_shift):
    make_shift(hours=4 / 60, lead_minutes=[1])

    expect(open_cards().locator(".shift-card-pace")).to_have_text("4 min")


def test_shift_left_running_for_days_has_no_hourly_bars(open_cards, make_shift):
    make_shift(start=BASE_TIME - timedelta(days=3), hours=60, lead_minutes=[5, 3000])

    card = open_cards().first

    expect(card.locator(".shift-card-leads")).to_have_text("2 leads")
    expect(card.locator(".shift-card-hours")).to_have_count(0)


@pytest.mark.browser_context_args(timezone_id="America/New_York")
def test_card_uses_local_time(open_cards, make_shift):
    make_shift(start=datetime(2026, 1, 16, 1, 0), hours=1, lead_minutes=[5, 10])  # 8pm the day before

    card = open_cards().first

    expect(card.locator(".shift-card-front")).to_contain_text("Thu, Jan 15")
    assert stats_on(card)["Shift window"] == "8:00 PM to 9:00 PM"
    assert stats_on(card)["Peak hour"] == "8 PM · 2 leads"


def test_no_shifts_shows_a_note(page, app_url):
    page.goto(app_url)

    expect(page.locator("#no-shifts-note")).to_be_visible()
    expect(page.locator("#shift-deck")).to_be_hidden()


def test_tapping_flips_the_card_and_back(open_cards, make_shift):
    make_shift(hours=1, lead_minutes=[5])
    card = open_cards().first
    front, back = card.locator(".shift-card-front"), card.locator(".shift-card-back")
    expect(front).to_be_visible()
    expect(back).to_be_hidden()

    card.click()
    expect(back).to_be_visible()
    expect(front).to_be_hidden()

    card.locator(".shift-card-flip").click()
    expect(front).to_be_visible()
    expect(back).to_be_hidden()


def test_text_is_never_reversed_during_a_flip(page, open_cards, make_shift):
    make_shift(hours=1, lead_minutes=[5])
    open_cards()

    for _ in ("to the back", "to the front"):
        reversed_at = page.evaluate(
            """() => {
                const card = document.querySelector('.shift-card');
                const turner = card.querySelector('.shift-card-turner');
                const shows = side => getComputedStyle(card.querySelector(side)).visibility === 'visible';
                card.click();
                const turns = card.getAnimations({ subtree: true });
                if (!turns.some(turn => turn.transitionProperty === 'transform')) throw new Error('No flip');
                turns.forEach(turn => turn.pause());
                const reversed = [];
                for (let ms = 0; ms < 400; ms += 10) {
                    turns.forEach(turn => { turn.currentTime = ms; });
                    const facing = new DOMMatrix(getComputedStyle(turner).transform).m11; // 0 is edge-on
                    if ((shows('.shift-card-front') && facing < -0.01) || (shows('.shift-card-back') && facing > 0.01)) {
                        reversed.push(ms);
                    }
                }
                turns.forEach(turn => turn.finish());
                return reversed;
            }"""
        )
        assert reversed_at == []


def test_keyboard_flips_and_moves(page, open_cards, make_shift):
    for days in range(8):
        make_shift(start=BASE_TIME - timedelta(days=days), hours=1)
    card = open_cards().first

    card.locator(".shift-card-flip").focus()
    page.keyboard.press("Enter")
    expect(card.locator(".shift-card-back")).to_be_visible()
    expect(card.locator(".shift-card-flip")).to_be_focused()

    page.keyboard.press("ArrowRight")
    expect_at_card(page, 1)
    page.keyboard.press("ArrowLeft")
    expect_at_card(page, 0)


def test_buttons_move_between_cards_and_stop_at_the_ends(page, open_cards, make_shift):
    for days in range(5):
        make_shift(start=BASE_TIME - timedelta(days=days), hours=1)
    page.set_viewport_size({"width": 500, "height": 800})
    open_cards()
    newer, older = page.locator("#newer-shift-btn"), page.locator("#older-shift-btn")
    expect(newer).to_be_disabled()

    older.click()
    expect_at_card(page, 1)
    expect(newer).to_be_enabled()

    page.evaluate("document.getElementById('shift-deck').scrollTo({left: 99999, behavior: 'instant'})")
    expect(older).to_be_disabled()
    newer.click()
    expect(older).to_be_enabled()


def drag(page, dx, dy):
    """Drags a finger from the middle of the first card's map."""
    box = page.locator(".shift-card-map").first.bounding_box()
    x, y = box["x"] + box["width"] * 0.8, box["y"] + box["height"] / 2
    touch = page.context.new_cdp_session(page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        point = {"x": x + dx * step / 10, "y": y + dy * step / 10}
        touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
        page.wait_for_timeout(16)
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


@phone(393)
def test_swiping_on_a_phone(page, open_cards, make_shift):
    for days in range(5):
        make_shift(start=BASE_TIME - timedelta(days=days), hours=4, lead_minutes=[5, 70, 80, 200])
    cards = open_cards()
    page.locator("#past-shifts").evaluate("e => e.scrollIntoView({block: 'start', behavior: 'instant'})")
    assert page.evaluate("document.documentElement.scrollWidth") == 393
    assert cards.nth(1).bounding_box()["x"] < 393 - 10  # The next card's edge shows
    expect(page.locator(".shift-deck-buttons")).to_be_hidden()

    before = page.evaluate("scrollY")
    drag(page, 0, 120)
    page.wait_for_function("before => before - scrollY > 50", arg=before, timeout=3000)
    expect_at_card(page, 0)

    drag(page, -220, 0)
    expect_at_card(page, 1)
    expect(page.locator(".shift-card.flipped")).to_have_count(0)


@phone(320)
def test_everything_fits_on_a_small_phone(page, open_cards, make_shift):
    make_shift(hours=12, lead_minutes=range(5, 720, 10))
    make_shift(start=BASE_TIME - timedelta(days=1), hours=1)

    card = open_cards().first

    for side in (".shift-card-front", ".shift-card-back"):
        assert card.locator(side).evaluate(
            """e => e.scrollWidth <= e.clientWidth
                && e.lastElementChild.offsetTop + e.lastElementChild.offsetHeight <= e.clientHeight - 36"""
        ), side


def gold_cards(page):
    return page.locator(".shift-card.gold .shift-card-front .shift-card-heading span").all_text_contents()


@pytest.mark.parametrize(
    "lead_counts, gold",
    [
        ([3, 7, 5], ["No. 2"]),
        ([7, 3, 7], ["No. 3", "No. 1"]),  # Ties are all gold
        ([7, 3, 8], ["No. 3"]),
        ([7], []),  # Nothing to beat yet
        ([0, 0], []),
    ],
)
def test_gold_goes_to_the_most_leads(page, open_cards, make_shift, lead_counts, gold):
    for day, count in enumerate(lead_counts):
        make_shift(start=BASE_TIME + timedelta(days=day), hours=2, lead_minutes=range(count))

    open_cards()

    assert gold_cards(page) == gold
    assert page.locator(".shift-card-badge.best").all_text_contents() == ["★ Best shift"] * len(gold)


def test_goal_badge_needs_fifteen_leads(open_cards, make_shift):
    for day, count in enumerate([14, 15, 16]):
        make_shift(start=BASE_TIME + timedelta(days=day), hours=2, lead_minutes=range(count))

    cards = open_cards()  # Newest first

    assert [cards.nth(i).locator(".shift-card-badge.goal").count() for i in range(3)] == [1, 1, 0]
    assert cards.first.locator(".shift-card-badge").all_text_contents() == ["★ Best shift", "Goal reached"]


def test_beating_the_record_moves_the_gold(page, app_url, make_shift):
    make_shift(hours=1)
    make_shift(start=BASE_TIME + timedelta(days=1), hours=1, lead_minutes=[5])
    page.goto(app_url)
    expect(page.locator(".shift-card.gold")).to_have_count(1)
    assert gold_cards(page) == ["No. 2"]
    page.locator("#start-shift-btn").click()
    for count in ("1", "2"):
        page.locator("#log-lead-btn").click()
        expect(page.locator("#lead-count")).to_have_text(count)
        page.wait_for_timeout(600)  # Past the double-click cooldown

    page.locator("#end-shift-btn").click()

    expect(page.locator(".shift-card")).to_have_count(3)
    assert gold_cards(page) == ["No. 3"]


def test_ending_a_shift_adds_its_card(page, app_url, make_shift):
    make_shift(hours=1, lead_minutes=[5, 10])
    page.goto(app_url)
    expect(page.locator(".shift-card")).to_have_count(1)
    page.locator("#start-shift-btn").click()
    page.locator("#log-lead-btn").click()
    expect(page.locator("#lead-count")).to_have_text("1")

    page.locator("#end-shift-btn").click()

    expect(page.locator(".shift-card")).to_have_count(2)
    expect(page.locator(".shift-card-leads").first).to_have_text("1 lead")


def test_reloading_stats_keeps_the_users_place(page, open_cards, make_shift):
    for days in range(8):
        make_shift(start=BASE_TIME - timedelta(days=days), hours=1)
    card = open_cards().first
    card.click()
    page.locator("#older-shift-btn").click()
    expect_at_card(page, 1)

    page.evaluate("loadStats()")

    expect_at_card(page, 1)
    expect(page.locator(".shift-card.flipped")).to_have_count(1)
