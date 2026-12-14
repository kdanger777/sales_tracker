from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from models import Lead, LeadLocation, ShiftLocation, ShiftMap, db
from tests.conftest import BASE_TIME
from tests.e2e.test_dashboard import phone
from tests.e2e.test_lead_location import faked, located, log_lead, start_shift, wait_for  # noqa: F401  (fixtures)

pytestmark = pytest.mark.e2e

MAP_JS = Path(__file__).parents[2] / "static" / "js" / "shift-map.js"
WIDTH, HEIGHT, PADDING = 600, 424, 50


def point(latitude, longitude, kind="lead", vague=False):
    return {"latitude": latitude, "longitude": longitude, "kind": kind, "vague": vague}


@pytest.fixture
def plan(page):
    page.add_script_tag(path=MAP_JS)
    return lambda points: page.evaluate("points => planShiftMap(points)", points)


@pytest.fixture
def add_route(app, make_shift):
    """A finished shift with a location for its start, end and leads, except any left out."""

    def _add_route(days_ago=0, leads=3, missing=(), vague=()):
        shift_id = make_shift(
            start=BASE_TIME - timedelta(days=days_ago), hours=1, lead_minutes=[5 * (i + 1) for i in range(leads)]
        )
        with app.app_context():
            def reading(step):
                return {"latitude": 40.75 + step / 1000, "longitude": -73.98, "accuracy_m": 10, "captured_at": BASE_TIME}

            db.session.add(ShiftLocation(shift_id=shift_id, kind="start", **reading(0)))
            for number, lead in enumerate(Lead.query.filter_by(shift_id=shift_id).order_by(Lead.timestamp), start=1):
                if number not in missing:
                    accuracy = {"accuracy_m": 500} if number in vague else {}
                    db.session.add(LeadLocation(lead_id=lead.id, **{**reading(number), **accuracy}))
            db.session.add(ShiftLocation(shift_id=shift_id, kind="end", **reading(leads + 1)))
            db.session.commit()
        return shift_id

    return _add_route


def maps_saved(app):
    with app.app_context():
        return {shift_map.shift_id for shift_map in ShiftMap.query}


def show_cards(page):
    page.locator("#past-shifts").evaluate("e => e.scrollIntoView({block: 'start', behavior: 'instant'})")


def expect_map_shown(card):
    expect(card.locator(".shift-card-map img")).to_be_visible()
    card.page.wait_for_function("image => image.naturalWidth === 600", arg=card.locator("img").element_handle())


# Planning the picture


def test_every_point_fits_inside_the_map(plan):
    result = plan([point(40.750, -73.980, "start"), point(40.754, -73.975), point(40.748, -73.990, "end")])

    assert [mark["kind"] for mark in result["marks"]] == ["start", "lead", "end"]
    for mark in result["marks"]:
        assert PADDING - 1 <= mark["x"] <= WIDTH - PADDING + 1
        assert PADDING - 1 <= mark["y"] <= HEIGHT - PADDING + 1
    start, lead, end = result["marks"]
    assert end["x"] < start["x"] < lead["x"]  # West is left
    assert lead["y"] < start["y"] < end["y"]  # North is up


def test_tiles_cover_the_whole_map(plan):
    tiles = plan([point(40.750, -73.980), point(40.754, -73.975)])["tiles"]

    assert 4 <= len(tiles) <= 12
    assert min(t["x"] for t in tiles) <= 0 and max(t["x"] for t in tiles) + 256 >= WIDTH
    assert min(t["y"] for t in tiles) <= 0 and max(t["y"] for t in tiles) + 256 >= HEIGHT


def test_tile_address_matches_openstreetmap(plan):
    """Big Ben is on tile 65490, 43588 at zoom 17, from OpenStreetMap's published formula."""
    result = plan([point(51.5007, -0.1246)])

    middle = next(
        t for t in result["tiles"] if t["x"] <= WIDTH / 2 < t["x"] + 256 and t["y"] <= HEIGHT / 2 < t["y"] + 256
    )
    assert middle["url"] == "https://tile.openstreetmap.org/17/65490/43588.png"


def test_vague_points_do_not_change_the_zoom_or_the_line(plan):
    precise = [point(40.750, -73.980, "start"), point(40.754, -73.975)]

    without = plan(precise)
    result = plan([precise[0], point(40.760, -73.960, vague=True), precise[1]])

    assert result["zoom"] == without["zoom"] and result["tiles"] == without["tiles"]
    assert result["line"] == without["marks"]
    assert [mark["vague"] for mark in result["marks"]] == [False, True, False]


def test_only_vague_points_are_still_mapped(plan):
    result = plan([point(40.750, -73.980, vague=True), point(40.754, -73.975, vague=True)])

    assert all(0 <= mark["x"] <= WIDTH and 0 <= mark["y"] <= HEIGHT for mark in result["marks"])
    assert result["line"] == []


def test_points_a_world_apart_still_give_a_map(plan):
    result = plan([point(-33.9, 151.2), point(40.7, -74.0)])

    assert 0 < len(result["tiles"]) <= 16
    assert all(0 <= mark["x"] <= WIDTH and 0 <= mark["y"] <= HEIGHT for mark in result["marks"])


# Maps on the cards


def test_map_is_made_once_then_reused(app, page, app_url, add_route, tiles):
    shift_id = add_route()
    page.goto(app_url)
    show_cards(page)

    expect_map_shown(page.locator(".shift-card"))
    assert maps_saved(app) == {shift_id}
    asked_for = len(tiles)
    assert asked_for > 0
    expect(page.locator(".shift-card-map-notes")).to_have_text("© OpenStreetMap contributors")

    page.reload()
    show_cards(page)
    expect_map_shown(page.locator(".shift-card"))
    assert len(tiles) == asked_for


def test_the_path_is_drawn_on_the_map(page, app_url, add_route):
    add_route()
    page.goto(app_url)
    show_cards(page)
    expect_map_shown(page.locator(".shift-card"))

    colours = page.locator(".shift-card-map img").evaluate(
        """image => {
            const canvas = document.createElement('canvas');
            canvas.width = 600; canvas.height = 424;
            const context = canvas.getContext('2d');
            context.drawImage(image, 0, 0);
            const data = context.getImageData(0, 0, 600, 424).data;
            const near = (i, rgb) => rgb.every((value, c) => Math.abs(data[i + c] - value) < 24);
            const count = {start: 0, lead: 0, end: 0};
            for (let i = 0; i < data.length; i += 4) {
                if (near(i, [25, 135, 84])) count.start++;
                if (near(i, [13, 110, 253])) count.lead++;
                if (near(i, [33, 37, 41])) count.end++;
            }
            return count;
        }"""
    )
    assert colours["start"] > 300 and colours["lead"] > 500 and colours["end"] > 300


@phone(393)
def test_maps_are_only_made_for_cards_in_view(app, page, app_url, add_route, tiles):
    ids = [add_route(days_ago=days) for days in range(6)]
    page.goto(app_url)
    expect(page.locator(".shift-card")).to_have_count(6)
    page.evaluate("scrollTo({top: 0, behavior: 'instant'})")
    page.set_viewport_size({"width": 393, "height": 300})
    page.wait_for_timeout(800)
    assert tiles == [] and maps_saved(app) == set()  # The cards are further down the page

    page.set_viewport_size({"width": 393, "height": 659})
    show_cards(page)
    expect_map_shown(page.locator(".shift-card").first)
    page.wait_for_timeout(800)
    assert maps_saved(app) == {ids[0]}

    page.evaluate("document.getElementById('shift-deck').scrollTo({left: 99999, behavior: 'instant'})")
    expect_map_shown(page.locator(".shift-card").last)
    assert maps_saved(app) == {ids[0], ids[5]}


def test_shift_without_locations_says_so(page, app_url, make_shift, tiles):
    make_shift(hours=1, lead_minutes=[5, 10])
    page.goto(app_url)
    show_cards(page)

    expect(page.locator(".shift-card-map")).to_have_text("No locations for this shift")
    expect(page.locator(".shift-card-map-notes")).to_have_text("")
    page.wait_for_timeout(600)
    assert tiles == []


@pytest.mark.parametrize(
    "missing, note", [((2,), "1 of 3 leads has no location"), ((1, 3), "2 of 3 leads have no location")]
)
def test_missing_lead_locations_are_counted(page, app_url, add_route, missing, note):
    add_route(missing=missing)
    page.goto(app_url)

    expect(page.locator(".shift-card-map-notes span")).to_have_text(note)


@phone(393)
def test_failed_map_is_tried_again_on_coming_back(app, page, app_url, add_route):
    for days in range(3):
        add_route(days_ago=days)
    # A broken image rather than a refused request, which would log a console error
    broken = lambda route: route.fulfill(body=b"", content_type="image/png", headers={"Access-Control-Allow-Origin": "*"})  # noqa: E731
    page.route("https://tile.openstreetmap.org/**", broken)
    page.goto(app_url)
    show_cards(page)
    first = page.locator(".shift-card").first
    expect(first.locator(".shift-card-map")).to_contain_text("Couldn't draw the map")
    assert maps_saved(app) == set()

    page.unroute("https://tile.openstreetmap.org/**", broken)
    deck = page.locator("#shift-deck")
    deck.evaluate("e => e.scrollTo({left: 99999, behavior: 'instant'})")
    expect_map_shown(page.locator(".shift-card").last)
    deck.evaluate("e => e.scrollTo({left: 0, behavior: 'instant'})")

    expect_map_shown(first)


# The loading screen


def test_loading_screen_waits_for_the_last_locations_then_opens_the_card(app, faked, app_url, dialogs, tiles):  # noqa: F811
    screen, step = faked.locator("#finishing-screen"), faked.locator("#finishing-step")
    start_shift(faked, app_url)
    faked.evaluate("deliverReading(40.7500, -73.9800, 8, 0)")
    log_lead(faked, 1)  # Its location is still on the way when the shift ends

    faked.locator("#end-shift-btn").click()
    expect(step).to_have_text("Getting your final location")
    faked.wait_for_timeout(500)
    expect(screen).to_be_visible()
    assert tiles == []

    faked.evaluate("deliverReading(40.7520, -73.9790, 8, 0)")  # Answers both the lead and the end
    expect(screen).to_be_hidden()
    card = faked.locator(".shift-card")
    expect(card).to_have_count(1)
    expect_map_shown(card)
    expect(card).to_be_in_viewport(ratio=0.6)
    expect(card.locator(".shift-card-map-notes span")).to_have_text("")  # The late lead was counted
    with app.app_context():
        assert (LeadLocation.query.count(), ShiftLocation.query.count(), ShiftMap.query.count()) == (1, 2, 1)
    assert dialogs == []


def test_loading_screen_gives_up_on_a_location_that_never_comes(app, faked, app_url, dialogs):  # noqa: F811
    faked.clock.install()
    start_shift(faked, app_url)
    faked.evaluate("deliverReading(40.7500, -73.9800, 8, 0)")
    wait_for(lambda: faked.evaluate("watches.size") == 0)
    faked.locator("#end-shift-btn").click()
    expect(faked.locator("#finishing-screen")).to_be_visible()

    faked.clock.run_for(16_000)

    expect(faked.locator("#finishing-screen")).to_be_hidden()
    expect_map_shown(faked.locator(".shift-card"))  # From the start alone
    assert dialogs == []


def test_escape_does_not_close_the_loading_screen(faked, app_url):  # noqa: F811
    start_shift(faked, app_url)
    faked.locator("#end-shift-btn").click()
    expect(faked.locator("#finishing-screen")).to_be_visible()

    faked.keyboard.press("Escape")

    faked.wait_for_timeout(200)
    expect(faked.locator("#finishing-screen")).to_be_visible()


def test_loading_screen_closes_when_the_map_cannot_be_drawn(app, located, app_url, dialogs):  # noqa: F811
    located.route(
        "https://tile.openstreetmap.org/**",
        lambda route: route.fulfill(body=b"", content_type="image/png", headers={"Access-Control-Allow-Origin": "*"}),
    )
    start_shift(located, app_url)

    located.locator("#end-shift-btn").click()

    expect(located.locator("#finishing-screen")).to_be_hidden()
    expect(located.locator(".shift-card-map")).to_contain_text("Couldn't draw the map")
    assert maps_saved(app) == set()
    assert dialogs == []
