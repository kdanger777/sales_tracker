from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from config import TestConfig
from models import Lead, Shift, db

# A fixed time, so results don't depend on when the tests run. Stored without
# tzinfo because that is how SQLite returns datetimes.
BASE_TIME = datetime(2026, 1, 15, 9, 0)


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        # Stop immediately rather than run a test against a real database.
        assert db.engine.url.database in (None, ":memory:")
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_shift(app):
    """Create a shift. Pass hours=None for a shift still active. Returns its id.

    lead_minutes gives each lead's offset from the shift start.
    """

    def _make_shift(start=BASE_TIME, hours=1.0, lead_minutes=()):
        with app.app_context():
            end = None if hours is None else start + timedelta(hours=hours)
            shift = Shift(start_time=start, end_time=end)
            db.session.add(shift)
            db.session.flush()
            for minutes in lead_minutes:
                db.session.add(
                    Lead(
                        shift_id=shift.id,
                        timestamp=start + timedelta(minutes=minutes),
                        notes="seeded lead",
                    )
                )
            db.session.commit()
            return shift.id

    return _make_shift


@pytest.fixture
def recent_start():
    """A naive UTC start time one hour ago, for elapsed-time checks."""
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
