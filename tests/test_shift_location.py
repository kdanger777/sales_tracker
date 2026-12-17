from datetime import datetime

import pytest
from sqlalchemy import inspect, text

from models import ShiftLocation, db
from tests.conftest import shift_key

# 2026-01-15 09:05:00 UTC, as the phone sends it: milliseconds since 1970
CAPTURED_MS = 1768467900000
VALID = {
    "kind": "start", "latitude": 40.7128, "longitude": -74.006,
    "accuracy": 12.5, "captured_at": CAPTURED_MS,
}


@pytest.fixture
def shift_id(make_shift):
    return make_shift(hours=None)


def post_location(client, shift_id, body):
    return client.post(f"/api/shift/{shift_key(shift_id)}/location", json=body)


def stored(app):
    with app.app_context():
        return [
            (loc.shift_id, loc.kind, loc.latitude, loc.longitude, loc.accuracy_m, loc.captured_at)
            for loc in ShiftLocation.query.order_by(ShiftLocation.id)
        ]


def test_saves_start_location(app, client, shift_id):
    response = post_location(client, shift_id, VALID)

    assert response.status_code == 201
    assert stored(app) == [(shift_id, "start", 40.7128, -74.006, 12.5, datetime(2026, 1, 15, 9, 5))]


def test_end_location_can_arrive_after_shift_ends(app, client, make_shift):
    ended = make_shift(hours=1)

    assert post_location(client, ended, {**VALID, "kind": "end"}).status_code == 201
    assert stored(app)[0][:2] == (ended, "end")


def test_each_shift_has_its_own_start_and_end(app, client, make_shift):
    first, second = make_shift(hours=1), make_shift(hours=1)

    for shift in (first, second):
        for kind in ("start", "end"):
            assert post_location(client, shift, {**VALID, "kind": kind}).status_code == 201

    assert [row[:2] for row in stored(app)] == [
        (first, "start"), (first, "end"), (second, "start"), (second, "end"),
    ]


@pytest.mark.parametrize("kind", ["start", "end"])
def test_second_location_of_same_kind_is_refused(app, client, shift_id, kind):
    post_location(client, shift_id, {**VALID, "kind": kind})

    response = post_location(client, shift_id, {**VALID, "kind": kind, "latitude": 0})

    assert response.status_code == 409
    assert [row[2] for row in stored(app)] == [40.7128]


def test_unknown_shift_is_refused(client):
    assert post_location(client, 999, VALID).status_code == 404


@pytest.mark.parametrize("kind", ["middle", "", None, 1, ["start"]])
def test_invalid_kind_is_refused(app, client, shift_id, kind):
    assert post_location(client, shift_id, {**VALID, "kind": kind}).status_code == 400
    assert stored(app) == []


# The value checks are shared with leads and covered fully in test_lead_location.py
@pytest.mark.parametrize("missing", list(VALID))
def test_missing_values_are_refused(app, client, shift_id, missing):
    body = {k: v for k, v in VALID.items() if k != missing}

    assert post_location(client, shift_id, body).status_code == 400
    assert stored(app) == []


def test_body_that_is_not_an_object_is_refused(client, shift_id):
    assert post_location(client, shift_id, [1, 2]).status_code == 400


def test_requires_sign_in_when_password_is_set(app, shift_id):
    app.config["APP_PASSWORD"] = "a-long-test-password"

    assert app.test_client().post(f"/api/shift/{shift_key(shift_id)}/location", json=VALID).status_code == 401
    assert stored(app) == []


def test_table_is_added_to_an_existing_database(app, shift_id):
    """There are no migrations, so create_all() has to be enough on a database already in use."""
    with app.app_context():
        db.session.execute(text("DROP TABLE shift_location"))
        db.session.commit()

        db.create_all()

        assert "shift_location" in inspect(db.engine).get_table_names()
        assert db.session.execute(text("SELECT COUNT(*) FROM shift")).scalar() == 1
