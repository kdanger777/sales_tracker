from datetime import timezone

import pytest

from models import Lead, Shift
from seed_data import EASTERN, seed_data
from tests.conftest import BASE_TIME


def test_seed_creates_five_completed_shifts_and_one_active(app):
    seed_data(app)

    with app.app_context():
        assert Shift.query.filter(Shift.end_time != None).count() == 5  # noqa: E711
        assert Shift.query.filter_by(end_time=None).count() == 1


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
        assert Shift.query.count() == 6


def test_seeded_data_works_with_stats(app, client):
    seed_data(app)

    stats = client.get("/api/stats").json

    assert stats["total_shifts"] == 5
    assert stats["avg_time_per_lead"] > 0
    assert stats["avg_leads_per_shift"] == pytest.approx(stats["total_leads"] / 5)
