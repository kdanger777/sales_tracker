import pytest

from models import Lead, LeadLocation, ShiftLocation, ShiftMap, db
from routes import MAX_MAP_BYTES
from tests.conftest import BASE_TIME

JPEG = b"\xff\xd8\xff\xe0 a small picture"
READING = {"latitude": 40.7, "longitude": -74.0, "accuracy_m": 10, "captured_at": BASE_TIME}


def put_map(client, shift_id, image=JPEG):
    return client.put(f"/api/shift/{shift_id}/map", data=image, content_type="image/jpeg")


def saved_maps(app):
    with app.app_context():
        return {shift_map.shift_id: shift_map.image for shift_map in ShiftMap.query}


def stats_for(client, shift_id):
    return next(s for s in client.get("/api/stats").json["shifts"] if s["id"] == shift_id)


def test_saved_map_is_returned(client, make_shift):
    shift_id = make_shift(hours=1)

    saved = put_map(client, shift_id)
    response = client.get(f"/api/shift/{shift_id}/map")

    assert saved.status_code == 200
    assert (response.data, response.mimetype) == (JPEG, "image/jpeg")
    assert response.cache_control.private and response.cache_control.max_age > 0
    assert stats_for(client, shift_id)["map_version"] == saved.json["map_version"]


def test_saving_again_replaces_the_map(app, client, make_shift):
    """Two open tabs could both draw it."""
    shift_id = make_shift(hours=1)
    put_map(client, shift_id)

    assert put_map(client, shift_id, JPEG + b"2").status_code == 200
    assert saved_maps(app) == {shift_id: JPEG + b"2"}


def test_active_shift_cannot_have_a_map(app, client, make_shift):
    assert put_map(client, make_shift(hours=None)).status_code == 409
    assert saved_maps(app) == {}


def test_unknown_shift_is_refused(client):
    assert put_map(client, 999).status_code == 404


def test_shift_without_a_map(client, make_shift):
    assert client.get(f"/api/shift/{make_shift(hours=1)}/map").status_code == 404


@pytest.mark.parametrize(
    "image, status", [(b"", 400), (b"<script>alert(1)</script>", 400), (JPEG + b"x" * MAX_MAP_BYTES, 413)]
)
def test_anything_but_a_small_jpeg_is_refused(app, client, make_shift, image, status):
    assert put_map(client, make_shift(hours=1), image).status_code == status
    assert saved_maps(app) == {}


def test_requires_sign_in_when_password_is_set(app, client, make_shift):
    shift_id = make_shift(hours=1)
    put_map(client, shift_id)
    app.config["APP_PASSWORD"] = "a-long-test-password"
    stranger = app.test_client()

    assert stranger.get(f"/api/shift/{shift_id}/map").status_code == 401
    assert put_map(stranger, shift_id, JPEG + b"2").status_code == 401
    assert saved_maps(app) == {shift_id: JPEG}


def test_stats_count_leads_without_a_location(app, client, make_shift):
    shift_id = make_shift(hours=1, lead_minutes=[5, 10, 15])
    with app.app_context():
        db.session.add(LeadLocation(lead_id=Lead.query.first().id, **READING))
        db.session.commit()

    shift = stats_for(client, shift_id)

    assert (shift["leads_without_location"], shift["has_locations"]) == (2, True)


def test_a_start_alone_counts_as_having_locations(app, client, make_shift):
    shift_id, other_id = make_shift(hours=1, lead_minutes=[5]), make_shift(hours=1)
    with app.app_context():
        db.session.add(ShiftLocation(shift_id=shift_id, kind="start", **READING))
        db.session.commit()

    assert stats_for(client, shift_id)["has_locations"] is True
    assert stats_for(client, other_id)["has_locations"] is False
