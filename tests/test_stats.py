from datetime import timedelta

import pytest
from sqlalchemy import event

from models import db
from tests.conftest import BASE_TIME


def test_stats_are_zero_without_completed_shifts(client, make_shift):
    make_shift(hours=None, lead_minutes=[1])

    stats = client.get("/api/stats").json

    assert stats["total_shifts"] == 0
    assert stats["total_leads"] == 0
    assert stats["avg_leads_per_shift"] == 0
    assert stats["avg_time_per_lead"] == 0
    assert stats["shifts"] == []
    assert stats["lead_times"] == []


def test_stats_averages_across_completed_shifts(client, make_shift):
    make_shift(hours=2, lead_minutes=[10, 20, 30, 40])
    make_shift(start=BASE_TIME + timedelta(days=1), hours=1, lead_minutes=[5, 15])

    stats = client.get("/api/stats").json

    assert stats["total_shifts"] == 2
    assert stats["total_leads"] == 6
    assert stats["avg_leads_per_shift"] == 3
    assert stats["avg_time_per_lead"] == pytest.approx(10800 / 6)


def test_stats_time_per_lead_is_zero_without_leads(client, make_shift):
    make_shift(hours=1)

    assert client.get("/api/stats").json["avg_time_per_lead"] == 0


def test_stats_exclude_active_shift_from_totals(client, make_shift):
    make_shift(hours=1, lead_minutes=[5])
    make_shift(start=BASE_TIME + timedelta(days=1), hours=None, lead_minutes=[5, 10])

    stats = client.get("/api/stats").json

    assert stats["total_shifts"] == 1
    assert stats["total_leads"] == 1


def test_stats_return_lead_times_with_utc_offset(client, make_shift):
    make_shift(hours=2, lead_minutes=[10, 50])

    assert client.get("/api/stats").json["lead_times"] == [
        "2026-01-15T09:10:00+00:00",
        "2026-01-15T09:50:00+00:00",
    ]


def test_stats_list_each_shift(client, make_shift):
    shift_id = make_shift(hours=2, lead_minutes=[10, 20])

    assert client.get("/api/stats").json["shifts"] == [
        {
            "id": shift_id,
            "start_time": "2026-01-15T09:00:00+00:00",
            "end_time": "2026-01-15T11:00:00+00:00",
            "duration": 7200,
            "lead_count": 2,
            "lead_times": [
                "2026-01-15T09:10:00+00:00",
                "2026-01-15T09:20:00+00:00",
            ],
            "leads_without_location": 2,
            "has_locations": False,
            "map_version": None,
        }
    ]


def test_stats_give_each_shift_its_own_leads(client, make_shift):
    make_shift(hours=1, lead_minutes=[5])
    make_shift(start=BASE_TIME + timedelta(days=1), hours=1)
    make_shift(start=BASE_TIME + timedelta(days=2), hours=1, lead_minutes=[10, 20])

    shifts = client.get("/api/stats").json["shifts"]

    assert [shift["lead_count"] for shift in shifts] == [1, 0, 2]
    assert shifts[2]["lead_times"] == ["2026-01-17T09:10:00+00:00", "2026-01-17T09:20:00+00:00"]


def test_stats_queries_do_not_grow_with_shifts(app, client, make_shift):
    queries = []
    with app.app_context():
        event.listen(db.engine, "before_cursor_execute", lambda *args: queries.append(args[2]))

    def count_queries():
        queries.clear()
        client.get("/api/stats")
        return len(queries)

    make_shift(hours=1, lead_minutes=[5])
    with_one = count_queries()
    for days in range(1, 6):
        make_shift(start=BASE_TIME + timedelta(days=days), hours=1, lead_minutes=[5, 10])

    assert count_queries() == with_one
