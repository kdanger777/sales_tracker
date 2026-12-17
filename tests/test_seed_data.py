import math
from datetime import timezone

import pytest

from models import Lead, LeadClientId, LeadLocation, Shift, ShiftClientId, ShiftLocation, ShiftMap, db
from seed_data import DEFAULT_CENTER, EASTERN, seed_data
from tests.conftest import BASE_TIME


@pytest.fixture(autouse=True)
def no_seed_center(monkeypatch):
    """Ignores any SEED_CENTER in the developer's own .env."""
    monkeypatch.delenv("SEED_CENTER", raising=False)


def metres_between(a, b):
    north = (a[0] - b[0]) * 111320
    east = (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0]))
    return math.hypot(north, east)


def position(location):
    return location.latitude, location.longitude


def eastern_date(stored):
    return stored.replace(tzinfo=timezone.utc).astimezone(EASTERN).date()


def test_seed_creates_six_weeks_of_shifts_and_one_active(app):
    seed_data(app)

    with app.app_context():
        completed = Shift.query.filter(Shift.end_time != None).all()  # noqa: E711
        assert 20 <= len(completed) <= 30
        assert Shift.query.filter_by(end_time=None).count() == 1


def test_completed_shifts_are_on_different_days(app):
    seed_data(app)

    with app.app_context():
        completed = Shift.query.filter(Shift.end_time != None).all()  # noqa: E711
        dates = [eastern_date(shift.start_time) for shift in completed]
        assert len(dates) == len(set(dates))


def test_seeded_shifts_have_expected_length_and_leads(app):
    seed_data(app)

    with app.app_context():
        for shift in Shift.query.filter(Shift.end_time != None):  # noqa: E711
            hours = (shift.end_time - shift.start_time).total_seconds() / 3600
            assert 3.5 <= hours <= 4.2
            assert 5 <= shift.leads.count() <= 20
            for lead in shift.leads:
                assert shift.start_time <= lead.timestamp <= shift.end_time


def test_seeded_shifts_fall_in_eastern_daytime(app):
    seed_data(app)

    with app.app_context():
        for shift in Shift.query.filter(Shift.end_time != None):  # noqa: E711
            start = shift.start_time.replace(tzinfo=timezone.utc).astimezone(EASTERN)
            end = shift.end_time.replace(tzinfo=timezone.utc).astimezone(EASTERN)
            assert 9 <= start.hour <= 14
            assert start.date() == end.date()
            assert end.hour <= 18


def test_seed_replaces_existing_data(app, make_shift):
    make_shift(hours=1, lead_minutes=[5])

    seed_data(app)

    with app.app_context():
        assert Lead.query.filter_by(notes="seeded lead").count() == 0
        assert Shift.query.filter_by(start_time=BASE_TIME).count() == 0
        assert Shift.query.filter_by(end_time=None).count() == 1
        assert 21 <= Shift.query.count() <= 31


def test_seed_removes_old_locations_and_maps(app, make_shift):
    """SQLite reuses ids, so a leftover location would belong to a new shift or lead."""
    shift_id = make_shift(hours=1, lead_minutes=[5])
    reading = {"latitude": 1, "longitude": 1, "accuracy_m": 5, "captured_at": BASE_TIME}
    with app.app_context():
        lead_id = Lead.query.filter_by(shift_id=shift_id).one().id
        db.session.add(LeadLocation(lead_id=lead_id, **reading))
        db.session.add(ShiftLocation(shift_id=shift_id, kind="start", **reading))
        db.session.add(ShiftMap(shift_id=shift_id, image=b"old", version=1))
        db.session.add(ShiftClientId(client_id="a" * 32, shift_id=shift_id))
        db.session.add(LeadClientId(client_id="b" * 32, lead_id=lead_id))
        db.session.commit()

    seed_data(app)

    with app.app_context():
        assert LeadLocation.query.filter_by(captured_at=BASE_TIME).count() == 0
        assert ShiftLocation.query.filter_by(captured_at=BASE_TIME).count() == 0
        assert ShiftMap.query.count() == 0
        assert ShiftClientId.query.count() == LeadClientId.query.count() == 0


def test_every_seeded_shift_has_a_start_and_only_finished_ones_an_end(app):
    seed_data(app)

    with app.app_context():
        for shift in Shift.query:
            kinds = {location.kind for location in ShiftLocation.query.filter_by(shift_id=shift.id)}
            assert kinds == ({"start", "end"} if shift.end_time else {"start"})


def test_seeded_readings_are_mostly_precise_with_some_vague_or_missing(app):
    seed_data(app)

    with app.app_context():
        accuracies = [loc.accuracy_m for model in (LeadLocation, ShiftLocation) for loc in model.query]
        assert all(5 <= accuracy <= 40 or 200 <= accuracy <= 900 for accuracy in accuracies)
        assert sum(accuracy <= 40 for accuracy in accuracies) > 0.8 * len(accuracies)
        assert 0.7 * Lead.query.count() < LeadLocation.query.count() < Lead.query.count()


def test_seeded_leads_are_a_short_walk_apart(app):
    seed_data(app)

    with app.app_context():
        compared = 0
        for shift in Shift.query:
            leads = shift.leads.order_by(Lead.timestamp, Lead.id).all()
            for a, b in zip(leads, leads[1:]):
                if not (a.location and b.location):
                    continue
                reading_error = a.location.accuracy_m + b.location.accuracy_m
                if reading_error <= 80:
                    compared += 1
                    assert metres_between(position(a.location), position(b.location)) <= 150 + reading_error + 1
        assert compared > 50


@pytest.mark.parametrize("setting, center", [(None, DEFAULT_CENTER), ("51.5007, -0.1246", (51.5007, -0.1246))])
def test_seeded_routes_start_near_the_chosen_center(app, monkeypatch, setting, center):
    if setting:
        monkeypatch.setenv("SEED_CENTER", setting)

    seed_data(app)

    with app.app_context():
        for start in ShiftLocation.query.filter_by(kind="start"):
            assert metres_between(center, position(start)) <= 1000 + start.accuracy_m + 5


@pytest.mark.parametrize("setting", ["London", "51.5", "51.5,-0.1,3", "95,0", "0,181", "nan,0"])
def test_invalid_center_stops_before_anything_is_deleted(app, make_shift, monkeypatch, setting):
    make_shift(hours=1, lead_minutes=[5])
    monkeypatch.setenv("SEED_CENTER", setting)

    with pytest.raises(SystemExit, match="SEED_CENTER"):
        seed_data(app)

    with app.app_context():
        assert Lead.query.filter_by(notes="seeded lead").count() == 1


def test_seeded_shift_has_a_path(app, client):
    seed_data(app)
    with app.app_context():
        shift_id = Shift.query.filter(Shift.end_time != None).first().id  # noqa: E711

    path = client.get(f"/api/shift/{shift_id}/path").json

    kinds = [point["kind"] for point in path["points"]]
    assert kinds[0] == "start" and kinds[-1] == "end"
    assert kinds.count("lead") == path["lead_count"] - path["leads_without_location"]


def test_seeded_data_works_with_stats(app, client):
    seed_data(app)

    stats = client.get("/api/stats").json

    assert 20 <= stats["total_shifts"] <= 30
    assert stats["avg_time_per_lead"] > 0
    assert stats["avg_leads_per_shift"] == pytest.approx(stats["total_leads"] / stats["total_shifts"])
