"""A shift belongs to the device that started it."""

from datetime import datetime, timedelta, timezone

import pytest

from models import Lead, LeadLocation, Shift, ShiftClientId, ShiftLocation, ShiftMap, db
from tests.conftest import BASE_TIME, DEVICE, lead_key, shift_key

READING = {"latitude": 40.7, "longitude": -74.0, "accuracy": 10, "captured_at": 1768467900000}


def end_from_elsewhere(client, shift_id, body=None):
    return client.post(f"/api/shift/{shift_id}/end-from-elsewhere", json={"confirm": True} if body is None else body)


def end_time(app, shift_id):
    with app.app_context():
        return db.session.get(Shift, shift_id).end_time


def ms(time):
    return time.replace(tzinfo=timezone.utc).timestamp() * 1000


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.mark.parametrize("device", [None, "", "d", "d" * 15, "a" * 16, "%" * 16, "D" * 16, "d" * 17])
def test_other_devices_never_get_the_ids(client, make_shift, device):
    shift_id = make_shift(hours=None, lead_minutes=[5, 10])

    response = client.get("/api/shift/active", headers={} if device is None else {"X-Device-Id": device})

    shift = response.json["active_shift"]
    assert (shift["id"], shift["mine"], shift["lead_count"]) == (shift_id, False, 2)
    assert DEVICE not in response.get_data(as_text=True)
    assert lead_key(1) not in response.get_data(as_text=True)


def test_the_starting_device_gets_its_shift_back(client, make_shift):
    shift_id = make_shift(hours=None)

    shift = client.get("/api/shift/active", headers={"X-Device-Id": DEVICE}).json["active_shift"]

    assert (shift["mine"], shift["client_id"]) == (True, shift_key(shift_id))


def test_no_other_response_gives_away_the_ids(client, make_shift):
    shift_id = make_shift(hours=1, lead_minutes=[5])

    for url in ("/", "/api/stats", f"/api/shift/{shift_id}/path"):
        body = client.get(url).get_data(as_text=True)
        assert DEVICE not in body and lead_key(1) not in body


def test_numbers_cannot_be_used_to_work_a_shift(app, client, make_shift):
    shift_id = make_shift(hours=None, lead_minutes=[5])

    responses = [
        client.post("/api/lead/add", json={"shift_id": shift_id}),
        client.post("/api/shift/end", json={"shift_id": shift_id}),
        client.post(f"/api/shift/{shift_id}/location", json={"kind": "start", **READING}),
        client.post("/api/lead/1/location", json=READING),
    ]

    assert all(response.status_code in (400, 404) for response in responses)
    with app.app_context():
        assert (Lead.query.count(), LeadLocation.query.count(), ShiftLocation.query.count()) == (1, 0, 0)
    assert end_time(app, shift_id) is None


def test_end_from_elsewhere_ends_it_now(app, client, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)

    assert end_from_elsewhere(client, shift_id).status_code == 200
    assert abs(end_time(app, shift_id) - now()) < timedelta(seconds=10)


def test_end_from_elsewhere_works_without_any_id(app, client, make_shift, recent_start):
    """A shift from before the IDs, or from seed_data.py."""
    shift_id = make_shift(start=recent_start, hours=None)
    with app.app_context():
        ShiftClientId.query.delete()
        db.session.commit()

    assert end_from_elsewhere(client, shift_id).status_code == 200
    assert end_time(app, shift_id) is not None


@pytest.mark.parametrize("body", [{}, {"confirm": False}, {"confirm": 1}, [True]])
def test_end_from_elsewhere_must_be_confirmed(app, client, make_shift, body):
    shift_id = make_shift(hours=None)

    assert end_from_elsewhere(client, shift_id, body).status_code == 400
    assert end_time(app, shift_id) is None


def test_a_form_on_another_site_cannot_end_a_shift(app, client, make_shift):
    shift_id = make_shift(hours=None)

    assert client.post(f"/api/shift/{shift_id}/end-from-elsewhere", data={"confirm": "true"}).status_code == 400
    assert end_time(app, shift_id) is None


def test_end_from_elsewhere_never_changes_an_ended_shift(app, client, make_shift):
    shift_id = make_shift(hours=1)

    assert end_from_elsewhere(client, shift_id).status_code == 200
    assert end_time(app, shift_id) == BASE_TIME + timedelta(hours=1)


def test_end_from_elsewhere_is_never_before_a_lead(app, client, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None, lead_minutes=[90])  # The phone's clock is ahead

    end_from_elsewhere(client, shift_id)

    assert end_time(app, shift_id) == recent_start + timedelta(minutes=90)


def test_end_from_elsewhere_of_an_unknown_shift(client):
    assert end_from_elsewhere(client, 999).status_code == 404


def test_end_from_elsewhere_requires_sign_in(app, client, make_shift):
    shift_id = make_shift(hours=None)
    app.config["APP_PASSWORD"] = "a-long-test-password"

    assert end_from_elsewhere(client, shift_id).status_code == 401
    assert end_time(app, shift_id) is None


@pytest.mark.parametrize("minutes", [-10, 10])
def test_the_starting_devices_end_replaces_one_from_elsewhere(app, client, make_shift, recent_start, minutes):
    shift_id = make_shift(start=recent_start, hours=None)
    end_from_elsewhere(client, shift_id)
    own_end = (now() + timedelta(minutes=minutes)).replace(microsecond=0)

    client.post("/api/shift/end", json={"shift_id": shift_key(shift_id), "tapped_at": ms(own_end)})

    assert end_time(app, shift_id) == own_end


def test_a_lead_after_an_end_from_elsewhere_counts(app, client, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)
    end_from_elsewhere(client, shift_id)
    client.put(f"/api/shift/{shift_id}/map", data=b"\xff\xd8\xff picture")
    tapped = (now() + timedelta(minutes=5)).replace(microsecond=0)

    response = client.post("/api/lead/add", json={"shift_id": shift_key(shift_id), "tapped_at": ms(tapped)})

    assert response.status_code == 200
    assert end_time(app, shift_id) == tapped
    with app.app_context():
        assert ShiftMap.query.count() == 0
