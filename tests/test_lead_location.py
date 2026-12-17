from datetime import datetime, timezone

import pytest

from models import Lead, LeadLocation, db
from tests.conftest import lead_key

# 2026-01-15 09:05:00 UTC, as the phone sends it: milliseconds since 1970
CAPTURED_MS = 1768467900000
VALID = {"latitude": 40.7128, "longitude": -74.006, "accuracy": 12.5, "captured_at": CAPTURED_MS}


@pytest.fixture
def lead_id(app, make_shift):
    shift_id = make_shift(hours=None, lead_minutes=[5])
    with app.app_context():
        return Lead.query.filter_by(shift_id=shift_id).one().id


def post_location(client, lead_id, body):
    return client.post(f"/api/lead/{lead_key(lead_id)}/location", json=body)


def stored(app, lead_id):
    with app.app_context():
        return LeadLocation.query.filter_by(lead_id=lead_id).one_or_none()


def test_saves_location_against_lead(app, client, lead_id):
    response = post_location(client, lead_id, VALID)

    assert response.status_code == 201
    location = stored(app, lead_id)
    assert (location.latitude, location.longitude, location.accuracy_m) == (40.7128, -74.006, 12.5)
    assert location.captured_at == datetime(2026, 1, 15, 9, 5)


def test_lead_reaches_its_location(app, client, lead_id):
    post_location(client, lead_id, VALID)

    with app.app_context():
        assert db.session.get(Lead, lead_id).location.latitude == 40.7128


def test_location_can_arrive_after_shift_ends(app, client, make_shift):
    """The reading can take a few seconds, and the shift may end meanwhile."""
    shift_id = make_shift(hours=1, lead_minutes=[59])
    with app.app_context():
        ended_lead = Lead.query.filter_by(shift_id=shift_id).one().id

    assert post_location(client, ended_lead, VALID).status_code == 201


def test_second_location_for_same_lead_is_refused(app, client, lead_id):
    post_location(client, lead_id, VALID)

    response = post_location(client, lead_id, {**VALID, "latitude": 0})

    assert response.status_code == 409
    assert stored(app, lead_id).latitude == 40.7128


def test_unknown_lead_is_refused(client):
    response = post_location(client, 999, VALID)

    assert response.status_code == 404


@pytest.mark.parametrize(
    "field, value",
    [
        ("latitude", 90.1),
        ("latitude", -90.1),
        ("longitude", 180.1),
        ("longitude", -180.1),
        ("accuracy", -1),
        ("latitude", True),
        ("latitude", "40.7"),
        ("latitude", None),
        ("longitude", float("nan")),
        ("accuracy", float("inf")),
        ("captured_at", "yesterday"),
        ("captured_at", 1e300),
    ],
)
def test_invalid_values_are_refused(app, client, lead_id, field, value):
    response = post_location(client, lead_id, {**VALID, field: value})

    assert response.status_code == 400
    assert stored(app, lead_id) is None


@pytest.mark.parametrize("missing", ["latitude", "longitude", "accuracy", "captured_at"])
def test_missing_values_are_refused(app, client, lead_id, missing):
    body = {k: v for k, v in VALID.items() if k != missing}

    assert post_location(client, lead_id, body).status_code == 400
    assert stored(app, lead_id) is None


@pytest.mark.parametrize("body", [[1, 2], "text", None])
def test_body_that_is_not_an_object_is_refused(client, lead_id, body):
    response = client.post(
        f"/api/lead/{lead_key(lead_id)}/location", data="null" if body is None else str(body),
        content_type="application/json",
    )

    assert response.status_code == 400


def test_edges_of_the_globe_are_accepted(app, client, lead_id):
    response = post_location(client, lead_id, {**VALID, "latitude": -90, "longitude": 180, "accuracy": 0})

    assert response.status_code == 201


def test_requires_sign_in_when_password_is_set(app, lead_id):
    app.config["APP_PASSWORD"] = "a-long-test-password"

    response = app.test_client().post(f"/api/lead/{lead_key(lead_id)}/location", json=VALID)

    assert response.status_code == 401
    assert stored(app, lead_id) is None
