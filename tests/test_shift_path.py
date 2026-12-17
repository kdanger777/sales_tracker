from datetime import timedelta

import pytest

from models import Lead, LeadLocation, ShiftLocation, db
from tests.conftest import BASE_TIME


@pytest.fixture
def locate(app):
    """Adds locations to a shift: its start and end, and its leads by their place in time order."""

    def _locate(shift_id, start=None, end=None, leads=None, accuracy=10):
        def reading(latitude):
            return {"latitude": latitude, "longitude": -74.0, "accuracy_m": accuracy, "captured_at": BASE_TIME}

        with app.app_context():
            for kind, latitude in (("start", start), ("end", end)):
                if latitude is not None:
                    db.session.add(ShiftLocation(shift_id=shift_id, kind=kind, **reading(latitude)))
            in_order = Lead.query.filter_by(shift_id=shift_id).order_by(Lead.timestamp).all()
            for number, latitude in (leads or {}).items():
                db.session.add(LeadLocation(lead_id=in_order[number - 1].id, **reading(latitude)))
            db.session.commit()

    return _locate


def get_path(client, shift_id):
    response = client.get(f"/api/shift/{shift_id}/path")
    assert response.status_code == 200
    return response.json


def summary(path):
    return [(point["kind"], point.get("number"), point["latitude"]) for point in path["points"]]


def test_path_has_start_lead_and_end(client, make_shift, locate):
    shift_id = make_shift(hours=1, lead_minutes=[5])
    locate(shift_id, start=40.1, end=40.3, leads={1: 40.2})

    shared = {"longitude": -74.0, "accuracy": 10, "vague": False}
    assert get_path(client, shift_id) == {
        "shift_id": shift_id,
        "lead_count": 1,
        "leads_without_location": 0,
        "revision": "1-1-2",
        "points": [
            {"kind": "start", "latitude": 40.1, "time": "2026-01-15T09:00:00+00:00", **shared},
            {"kind": "lead", "number": 1, "latitude": 40.2, "time": "2026-01-15T09:05:00+00:00", **shared},
            {"kind": "end", "latitude": 40.3, "time": "2026-01-15T10:00:00+00:00", **shared},
        ],
    }


def test_leads_are_in_time_order_not_the_order_saved(client, make_shift, locate):
    shift_id = make_shift(hours=1, lead_minutes=[50, 10, 30])
    locate(shift_id, leads={1: 40.1, 2: 40.2, 3: 40.3})

    path = get_path(client, shift_id)

    assert summary(path) == [("lead", 1, 40.1), ("lead", 2, 40.2), ("lead", 3, 40.3)]
    assert [point["time"][11:16] for point in path["points"]] == ["09:10", "09:30", "09:50"]


def test_leads_without_a_location_are_counted_and_keep_their_number(client, make_shift, locate):
    shift_id = make_shift(hours=1, lead_minutes=[10, 20, 30, 40])
    locate(shift_id, start=40.0, leads={2: 40.2, 4: 40.4})

    path = get_path(client, shift_id)

    assert summary(path) == [("start", None, 40.0), ("lead", 2, 40.2), ("lead", 4, 40.4)]
    assert (path["lead_count"], path["leads_without_location"]) == (4, 2)


@pytest.mark.parametrize("accuracy, vague", [(100, False), (100.1, True), (800, True)])
def test_points_worse_than_100_metres_are_vague(client, make_shift, locate, accuracy, vague):
    shift_id = make_shift(hours=1, lead_minutes=[5])
    locate(shift_id, start=40.1, end=40.3, leads={1: 40.2}, accuracy=accuracy)

    assert [point["vague"] for point in get_path(client, shift_id)["points"]] == [vague] * 3


def test_shift_without_locations_has_no_points(client, make_shift):
    path = get_path(client, make_shift(hours=1, lead_minutes=[5, 10]))

    assert path["points"] == []
    assert path["leads_without_location"] == 2


def test_path_leaves_out_other_shifts(client, make_shift, locate):
    first = make_shift(hours=1, lead_minutes=[5])
    second = make_shift(start=BASE_TIME + timedelta(days=1), hours=1, lead_minutes=[5])
    locate(first, start=1, end=3, leads={1: 2})
    locate(second, start=4, end=6, leads={1: 5})

    assert [latitude for _, _, latitude in summary(get_path(client, second))] == [4, 5, 6]


def test_active_shift_has_no_end(client, make_shift, locate):
    shift_id = make_shift(hours=None, lead_minutes=[5])
    locate(shift_id, start=40.1, leads={1: 40.2})

    assert summary(get_path(client, shift_id)) == [("start", None, 40.1), ("lead", 1, 40.2)]


def test_unknown_shift_is_refused(client):
    assert client.get("/api/shift/999/path").status_code == 404


def test_requires_sign_in_when_password_is_set(app, make_shift):
    shift_id = make_shift(hours=1)
    app.config["APP_PASSWORD"] = "a-long-test-password"

    assert app.test_client().get(f"/api/shift/{shift_id}/path").status_code == 401
