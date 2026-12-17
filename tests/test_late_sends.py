"""What the server does with taps that arrive late, twice or out of turn."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from config import TestConfig
from models import Lead, LeadLocation, Shift, ShiftLocation, ShiftMap, db
from tests.conftest import BASE_TIME, shift_key

SHIFT = "a" * 32
LEAD = "b" * 32
READING = {"latitude": 40.7, "longitude": -74.0, "accuracy": 10, "captured_at": 1768467900000}
JPEG = b"\xff\xd8\xff\xe0 a small picture"


def ms(minutes=0):
    return (BASE_TIME + timedelta(minutes=minutes)).replace(tzinfo=timezone.utc).timestamp() * 1000


def start(client, minutes=0, client_id=SHIFT):
    return client.post("/api/shift/start", json={"client_id": client_id, "tapped_at": ms(minutes)})


def lead(client, minutes, shift=SHIFT, client_id=LEAD):
    return client.post("/api/lead/add", json={"client_id": client_id, "shift_id": shift, "tapped_at": ms(minutes)})


def end(client, minutes, shift=SHIFT):
    return client.post("/api/shift/end", json={"shift_id": shift, "tapped_at": ms(minutes)})


def saved(app):
    with app.app_context():
        shifts = [(s.start_time, s.end_time) for s in Shift.query.order_by(Shift.id)]
        return shifts, [found.timestamp for found in Lead.query.order_by(Lead.id)]


def at(minutes):
    return BASE_TIME + timedelta(minutes=minutes)


def test_times_are_those_of_the_taps(app, client):
    start(client)
    lead(client, 20)
    end(client, 90)

    assert saved(app) == ([(at(0), at(90))], [at(20)])


def test_repeats_return_the_same_shift_and_lead(app, client):
    first = (start(client).json, lead(client, 5).json, end(client, 60).json)

    again = (start(client).json, lead(client, 5).json, end(client, 60).json)

    assert again == first
    assert saved(app) == ([(at(0), at(60))], [at(5)])


def test_simultaneous_repeats_are_saved_once(tmp_path):
    class FileConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'race.db'}"

    app = create_app(FileConfig)

    def eight_at_once(send):
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda _: send(app.test_client()), range(8)))

    starts = eight_at_once(start)
    leads = eight_at_once(lambda client: lead(client, 5))

    assert [r.status_code for r in starts + leads] == [200] * 16
    assert len({r.json["shift_id"] for r in starts}) == len({r.json["lead_id"] for r in leads}) == 1
    assert saved(app) == ([(at(0), None)], [at(5)])


def test_start_without_signal_is_kept_beside_a_running_shift(app, client, make_shift):
    other = make_shift(start=at(-30), hours=None)

    assert start(client).status_code == 200

    running = client.get("/api/shift/active", headers={"X-Device-Id": SHIFT[:16]}).json["active_shifts"]
    assert [(s.get("client_id"), s["mine"]) for s in running] == [(SHIFT, True), (None, False)]
    assert running[1]["id"] == other


def test_active_shift_gives_its_own_device_each_leads_id(client):
    start(client)
    lead(client, 5)

    active = client.get("/api/shift/active", headers={"X-Device-Id": SHIFT[:16]}).json["active_shift"]
    assert active["leads"][0]["client_id"] == LEAD


def test_lead_tapped_during_the_shift_arrives_after_it_ended(app, client):
    start(client)
    end(client, 60)

    assert lead(client, 59).status_code == 200
    assert saved(app)[1] == [at(59)]


def test_lead_tapped_at_the_moment_of_the_end_counts(client):
    start(client)
    end(client, 60)

    assert lead(client, 60).status_code == 200


def test_lead_from_before_the_shift_is_refused(app, client):
    start(client)

    assert lead(client, -2).status_code == 400
    assert saved(app)[1] == []


def test_lead_after_the_end_moves_the_end_to_it(app, client):
    """Only the device that started it can send one, so it was still selling."""
    start(client)
    end(client, 60)

    assert lead(client, 75).status_code == 200
    assert saved(app) == ([(at(0), at(75))], [at(75)])


def test_repeated_lead_is_confirmed_even_after_the_end_moved(client):
    start(client)
    first = lead(client, 20).json
    end(client, 20)

    assert lead(client, 20).json == first


def test_slightly_slow_clock_puts_a_lead_at_the_start(app, client):
    start(client)

    assert lead(client, -0.5).status_code == 200
    assert saved(app)[1] == [at(0)]


@pytest.mark.parametrize("second", [30, 120])
def test_the_starting_devices_latest_end_stands(app, client, second):
    start(client)
    end(client, 60)

    assert end(client, second).status_code == 200
    assert saved(app)[0] == [(at(0), at(second))]


def test_end_is_never_before_a_lead_or_the_start(app, client):
    start(client)
    lead(client, 40)

    end(client, -5)

    assert saved(app)[0] == [(at(0), at(40))]


@pytest.mark.parametrize("tapped_at", ["noon", None, True, float("nan"), 1e300, 0, 32503680000000])
@pytest.mark.parametrize("url", ["/api/shift/start", "/api/lead/add", "/api/shift/end"])
def test_impossible_times_are_refused(client, make_shift, url, tapped_at):
    shift_id = make_shift(hours=None)

    response = client.post(url, json={"client_id": LEAD, "shift_id": shift_key(shift_id), "tapped_at": tapped_at})

    assert response.status_code == 400
    assert response.json["error"] == "Invalid tapped_at"


@pytest.mark.parametrize("bad", ["abc", "A" * 32, "g" * 32, "a" * 33, 7, ["a"]])
@pytest.mark.parametrize("url", ["/api/shift/start", "/api/lead/add"])
def test_malformed_ids_are_refused(client, url, bad):
    assert client.post(url, json={"client_id": bad}).json["error"] == "Invalid client_id"


@pytest.mark.parametrize("ref", [True, 2 ** 70, "1", "c" * 32, [1]])
def test_lead_for_an_unknown_shift_is_refused(client, make_shift, ref):
    make_shift(hours=None)

    assert client.post("/api/lead/add", json={"shift_id": ref}).status_code == 400


@pytest.mark.parametrize("url", ["/api/shift/start", "/api/shift/end", "/api/lead/add"])
@pytest.mark.parametrize("body", ["[1]", "null", "not json"])
def test_odd_bodies_never_crash(client, url, body):
    assert client.post(url, data=body, content_type="application/json").status_code < 500


def test_locations_can_use_the_phones_ids(app, client):
    start(client)
    lead(client, 5)

    assert client.post(f"/api/shift/{SHIFT}/location", json={"kind": "start", **READING}).status_code == 201
    assert client.post(f"/api/lead/{LEAD}/location", json=READING).status_code == 201
    with app.app_context():
        assert ShiftLocation.query.count() == LeadLocation.query.count() == 1


@pytest.mark.parametrize(
    "late",
    [
        pytest.param(lambda client: lead(client, 30, client_id="c" * 32), id="lead"),
        pytest.param(lambda client: client.post(f"/api/lead/{LEAD}/location", json=READING), id="lead location"),
        pytest.param(
            lambda client: client.post(f"/api/shift/{SHIFT}/location", json={"kind": "end", **READING}),
            id="end location",
        ),
        pytest.param(lambda client: end(client, 50), id="earlier end"),
    ],
)
def test_anything_late_deletes_the_map(app, client, late):
    shift_id = start(client).json["shift_id"]
    lead(client, 5)
    end(client, 60)
    client.put(f"/api/shift/{shift_id}/map", data=JPEG)

    late(client)

    with app.app_context():
        assert db.session.get(ShiftMap, shift_id) is None


def test_repeats_keep_the_map(app, client):
    shift_id = start(client).json["shift_id"]
    lead(client, 5)
    client.post(f"/api/lead/{LEAD}/location", json=READING)
    end(client, 60)
    client.put(f"/api/shift/{shift_id}/map", data=JPEG)

    lead(client, 5)
    assert client.post(f"/api/lead/{LEAD}/location", json=READING).status_code == 409
    end(client, 60)

    with app.app_context():
        assert db.session.get(ShiftMap, shift_id) is not None


def test_map_of_an_outdated_path_is_refused(app, client):
    shift_id = start(client).json["shift_id"]
    end(client, 60)
    revision = client.get(f"/api/shift/{shift_id}/path").json["revision"]
    lead(client, 5)

    assert client.put(f"/api/shift/{shift_id}/map?revision={revision}", data=JPEG).status_code == 409
    with app.app_context():
        assert ShiftMap.query.count() == 0

    revision = client.get(f"/api/shift/{shift_id}/path").json["revision"]
    assert client.put(f"/api/shift/{shift_id}/map?revision={revision}", data=JPEG).status_code == 200
