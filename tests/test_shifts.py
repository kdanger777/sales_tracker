from datetime import timedelta

import pytest

from models import Shift, db
from tests.conftest import DEVICE, shift_key

NEW_ID = "f" * 32


def test_start_shift_creates_active_shift(app, client):
    response = client.post("/api/shift/start", json={"client_id": NEW_ID})

    assert response.status_code == 200
    with app.app_context():
        shift = db.session.get(Shift, response.json["shift_id"])
        assert shift.end_time is None


def test_cannot_start_a_shift_without_its_id(app, client):
    response = client.post("/api/shift/start")

    assert response.status_code == 400
    assert response.json["error"] == "Invalid client_id"
    with app.app_context():
        assert Shift.query.count() == 0


def test_can_start_shift_after_previous_one_ended(client, make_shift):
    make_shift(hours=1)

    assert client.post("/api/shift/start", json={"client_id": NEW_ID}).status_code == 200


def test_end_shift_records_end_time_and_duration(app, client, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)

    response = client.post("/api/shift/end", json={"shift_id": shift_key(shift_id)})

    assert response.status_code == 200
    assert response.json["shift_id"] == shift_id
    assert response.json["duration"] == pytest.approx(3600, abs=60)
    with app.app_context():
        assert db.session.get(Shift, shift_id).end_time is not None


def test_cannot_end_shift_twice(client, make_shift):
    shift_id = make_shift(hours=1)

    response = client.post("/api/shift/end", json={"shift_id": shift_key(shift_id)})

    assert response.status_code == 400
    assert response.json["error"] == "Shift already ended"


@pytest.mark.parametrize("shift_id", ["1", 1, None, 1.5])
def test_end_shift_needs_the_shifts_own_id(client, make_shift, shift_id):
    make_shift(hours=None)

    response = client.post("/api/shift/end", json={"shift_id": shift_id})

    assert response.status_code == 400
    assert response.json["error"] == "Invalid shift_id"


def test_end_shift_rejects_unknown_id(client):
    response = client.post("/api/shift/end", json={"shift_id": "9" * 32})

    assert response.status_code == 400
    assert response.json["error"] == "Invalid or missing shift_id"


def test_active_shift_is_none_without_active_shift(client, make_shift):
    make_shift(hours=1)

    assert client.get("/api/shift/active").json == {"active_shift": None}


def test_active_shift_reports_elapsed_time_and_leads(client, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None, lead_minutes=[5, 10])

    active = client.get("/api/shift/active", headers={"X-Device-Id": DEVICE}).json["active_shift"]

    assert active["id"] == shift_id
    assert active["elapsed_seconds"] == pytest.approx(3600, abs=60)
    assert active["start_time"] == f"{recent_start.isoformat()}+00:00"
    assert [lead["timestamp"] for lead in active["leads"]] == [
        f"{(recent_start + timedelta(minutes=5)).isoformat()}+00:00",
        f"{(recent_start + timedelta(minutes=10)).isoformat()}+00:00",
    ]
