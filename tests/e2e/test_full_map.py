import pytest
from playwright.sync_api import expect

from tests.e2e.test_dashboard import phone
from tests.e2e.test_shift_map import add_route, expect_map_shown, show_cards  # noqa: F401  (fixture)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.browser_context_args(timezone_id="UTC"),
]


@pytest.fixture
def open_map(page, app_url):
    """Opens the full-screen map of the card at this position."""

    def _open(card=0):
        if page.url == "about:blank":
            page.goto(app_url)
            show_cards(page)
        shown = page.locator(".shift-card").nth(card)
        expect_map_shown(shown)
        shown.locator(".shift-card-expand").click()
        expect(page.locator("#full-map-message")).to_be_hidden()
        return page.locator("#full-map-screen")

    return _open


def test_icon_opens_the_map_with_numbered_leads(page, open_map, add_route):  # noqa: F811
    add_route(leads=4, missing=(2,))

    screen = open_map()

    expect(screen).to_be_visible()
    assert screen.locator(".full-map-point.lead").all_text_contents() == ["1", "3", "4"]
    expect(screen.locator(".full-map-point.start")).to_have_count(1)
    expect(screen.locator(".full-map-point.end")).to_have_count(1)
    expect(screen.locator(".full-map-accuracy")).to_have_count(5)
    expect(screen.locator(".leaflet-control-attribution")).to_have_text("© OpenStreetMap contributors")
    expect(page.locator(".shift-card.flipped")).to_have_count(0)
    box = screen.bounding_box()
    assert (box["width"], box["height"]) == (page.viewport_size["width"], page.viewport_size["height"])


def test_leaflet_only_loads_when_a_map_is_opened(page, app_url, open_map, add_route):  # noqa: F811
    add_route()
    leaflet = []
    page.on("request", lambda request: "leaflet" in request.url and leaflet.append(request.url))
    page.goto(app_url)
    show_cards(page)
    expect_map_shown(page.locator(".shift-card"))
    assert leaflet == []

    open_map().locator("#close-full-map-btn").click()
    open_map()

    assert len(leaflet) == 2  # Its script and its styles, once


def test_tapping_the_rest_of_the_map_flips_the_card(page, app_url, add_route):  # noqa: F811
    add_route()
    page.goto(app_url)
    show_cards(page)
    card = page.locator(".shift-card")
    expect_map_shown(card)

    card.locator(".shift-card-map img").click()

    expect(card.locator(".shift-card-back")).to_be_visible()
    expect(page.locator("#full-map-screen")).to_be_hidden()


def test_tapping_a_point_says_when_it_happened(open_map, add_route):  # noqa: F811
    add_route(leads=2, vague=(2,))
    screen = open_map()
    popup = screen.locator(".leaflet-popup-content")

    for point, text in [
        (".start", "Shift started · 9:00 AM"),
        (".lead:not(.vague)", "Lead 1 · 9:05 AM"),
        (".lead.vague", "Lead 2 · 9:10 AM · rough location"),
        (".end", "Shift ended · 10:00 AM"),
    ]:
        screen.locator(f".full-map-point{point}").press("Enter")
        expect(popup.last).to_have_text(text)
    screen.locator(".full-map-point.start").click()
    expect(popup.last).to_have_text("Shift started · 9:00 AM")


def test_line_skips_vague_points(open_map, add_route):  # noqa: F811
    add_route(leads=3, vague=(2,))

    screen = open_map()

    expect(screen.locator(".full-map-point.vague")).to_have_text("2")
    points_on_line = screen.page.evaluate(
        """() => {
            let count = null;
            fullMap.eachLayer(layer => { if (layer instanceof L.Polyline) count = layer.getLatLngs().length; });
            return count;
        }"""
    )
    assert points_on_line == 4  # Start, two leads and the end


CLOSE = {
    "button": lambda page: page.locator("#close-full-map-btn").click(),
    "escape": lambda page: page.keyboard.press("Escape"),
    "back": lambda page: page.go_back(),
}


@phone(393)
@pytest.mark.parametrize("way", CLOSE)
def test_closing_returns_to_the_same_card(page, app_url, open_map, add_route, way):  # noqa: F811
    for days in range(4):
        add_route(days_ago=days)
    page.goto(app_url)
    show_cards(page)
    page.locator(".shift-card").nth(2).evaluate("e => e.scrollIntoView({inline: 'start', block: 'nearest', behavior: 'instant'})")
    place = "[scrollY, document.getElementById('shift-deck').scrollLeft]"
    expect_map_shown(page.locator(".shift-card").nth(2))
    before = page.evaluate(place)
    page.evaluate("window.samePage = true")

    for _ in range(2):  # It must work again after being closed once
        open_map(2)
        CLOSE[way](page)
        expect(page.locator("#full-map-screen")).to_be_hidden()
        page.wait_for_function("!history.state")

    assert page.evaluate(place) == before
    assert page.evaluate("window.samePage")
    expect(page.locator(".shift-card.flipped")).to_have_count(0)


def test_each_map_shows_its_own_shift(open_map, add_route):  # noqa: F811
    add_route(days_ago=0, leads=2)
    add_route(days_ago=1, leads=5)

    screen = open_map(0)
    expect(screen.locator(".full-map-point.lead")).to_have_count(2)
    screen.locator("#close-full-map-btn").click()

    expect(open_map(1).locator(".full-map-point.lead")).to_have_count(5)


@phone(393)
def test_map_can_be_dragged_and_zoomed(page, open_map, add_route):  # noqa: F811
    for days in range(3):
        add_route(days_ago=days)
    open_map()
    view = "(() => { const c = fullMap.getCenter(); return [c.lat, c.lng]; })()"
    before, zoom = page.evaluate(view), page.evaluate("fullMap.getZoom()")

    touch = page.context.new_cdp_session(page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 60, "y": 560}]})
    for step in range(1, 11):
        touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 60 + 15 * step, "y": 560}]})
        page.wait_for_timeout(16)
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    page.wait_for_function(f"before => {view}[1] < before - 0.0005", arg=before[1])  # Dragged east, so it shows further west
    assert page.evaluate("document.getElementById('shift-deck').scrollLeft") == 0
    page.locator(".leaflet-control-zoom-in").click()
    page.wait_for_function("zoom => fullMap.getZoom() === zoom + 1", arg=zoom)


def test_shift_without_locations_has_no_icon(page, app_url, make_shift):
    make_shift(hours=1, lead_minutes=[5])
    page.goto(app_url)

    expect(page.locator(".shift-card-map")).to_have_text("No locations for this shift")
    expect(page.locator(".shift-card-expand")).to_have_count(0)


def test_failed_load_says_so_and_can_be_tried_again(page, app_url, open_map, add_route):  # noqa: F811
    add_route()
    page.goto(app_url)
    show_cards(page)
    expect_map_shown(page.locator(".shift-card"))
    # Broken rather than refused, which would log a console error
    page.route("**/api/shift/*/path", lambda route: route.fulfill(body="", content_type="application/json"))
    page.locator(".shift-card-expand").click()
    expect(page.locator("#full-map-message")).to_contain_text("Couldn't load the map")
    page.locator("#close-full-map-btn").click()

    page.unroute("**/api/shift/*/path")

    expect(open_map().locator(".full-map-point.lead")).to_have_count(3)


@phone(320)
def test_icon_is_big_enough_to_tap(page, app_url, add_route):  # noqa: F811
    add_route()
    page.goto(app_url)
    show_cards(page)
    expect_map_shown(page.locator(".shift-card"))

    box = page.locator(".shift-card-expand").bounding_box()

    assert box["width"] >= 44 and box["height"] >= 44
