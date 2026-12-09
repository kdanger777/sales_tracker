import pytest

from models import Lead, db


def test_add_lead_saves_notes_against_shift(app, client, make_shift):
    shift_id = make_shift(hours=None)

    response = client.post(
        "/api/lead/add", json={"shift_id": shift_id, "notes": "Interested in demo"}
    )

    assert response.status_code == 200
    with app.app_context():
        lead = db.session.get(Lead, response.json["lead_id"])
        assert lead.shift_id == shift_id
        assert lead.notes == "Interested in demo"


def test_notes_default_to_empty(app, client, make_shift):
    shift_id = make_shift(hours=None)

    response = client.post("/api/lead/add", json={"shift_id": shift_id})

    with app.app_context():
        assert db.session.get(Lead, response.json["lead_id"]).notes == ""


def test_cannot_add_lead_to_ended_shift(app, client, make_shift):
    shift_id = make_shift(hours=1)

    response = client.post("/api/lead/add", json={"shift_id": shift_id})

    assert response.status_code == 400
    assert response.json["error"] == "Invalid shift"
    with app.app_context():
        assert Lead.query.count() == 0


@pytest.mark.parametrize("shift_id", [999, None])
def test_cannot_add_lead_to_unknown_shift(client, shift_id):
    response = client.post("/api/lead/add", json={"shift_id": shift_id})

    assert response.status_code == 400
    assert response.json["error"] == "Invalid shift"
