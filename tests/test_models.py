from datetime import timedelta

import pytest

from models import Shift, db
from tests.conftest import BASE_TIME


def test_duration_of_completed_shift(app):
    shift = Shift(start_time=BASE_TIME, end_time=BASE_TIME + timedelta(hours=2))

    assert shift.duration() == 7200


def test_duration_of_active_shift_loaded_from_database(app, make_shift, recent_start):
    shift_id = make_shift(start=recent_start, hours=None)

    with app.app_context():
        shift = db.session.get(Shift, shift_id)
        assert shift.duration() == pytest.approx(3600, abs=60)
