from datetime import timedelta

import pytest

from tests.conftest import BASE_TIME


def test_stats_are_zero_without_completed_shifts(client, make_shift):
    make_shift(hours=None, lead_minutes=[1])

    stats = client.get("/api/stats").json

    assert stats["total_shifts"] == 0
    assert stats["total_leads"] == 0
    assert stats["avg_leads_per_shift"] == 0
    assert stats["avg_time_per_lead"] == 0
    assert stats["shifts"] == []
    assert set(stats["time_distribution"].values()) == {0}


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


def test_stats_group_leads_by_hour(client, make_shift):
    # BASE_TIME is 09:00, so these fall at 09:10, 09:50 and 10:30.
    make_shift(hours=2, lead_minutes=[10, 50, 90])

    distribution = client.get("/api/stats").json["time_distribution"]

    assert distribution["9"] == 2
    assert distribution["10"] == 1
    assert sum(distribution.values()) == 3
    assert len(distribution) == 24


def test_stats_list_each_shift(client, make_shift):
    shift_id = make_shift(hours=2, lead_minutes=[10, 20])

    assert client.get("/api/stats").json["shifts"] == [
        {
            "id": shift_id,
            "start_time": BASE_TIME.isoformat(),
            "end_time": (BASE_TIME + timedelta(hours=2)).isoformat(),
            "duration": 7200,
            "lead_count": 2,
        }
    ]
