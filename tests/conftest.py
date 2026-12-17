from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from config import TestConfig
from models import Lead, LeadClientId, Shift, ShiftClientId, db

# A fixed time, so results don't depend on when the tests run. Stored without
# tzinfo because that is how SQLite returns datetimes.
BASE_TIME = datetime(2026, 1, 15, 9, 0)

# The device that make_shift's shifts were started on
DEVICE = "d" * 16


def shift_key(shift_id):
    """The ID that device gave a shift from make_shift."""
    return f"{DEVICE}{shift_id:016x}"


def lead_key(lead_id):
    """The ID that device gave a lead from make_shift."""
    return f"{'e' * 16}{lead_id:016x}"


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

    lead_minutes gives each lead's offset from the shift start. It's all from DEVICE, which to a
    browser test is another device, unless the test uses own_device.
    """

    def _make_shift(start=BASE_TIME, hours=1.0, lead_minutes=()):
        with app.app_context():
            end = None if hours is None else start + timedelta(hours=hours)
            shift = Shift(start_time=start, end_time=end)
            db.session.add(shift)
            db.session.flush()
            db.session.add(ShiftClientId(client_id=shift_key(shift.id), shift_id=shift.id))
            for minutes in lead_minutes:
                lead = Lead(
                    shift_id=shift.id,
                    timestamp=start + timedelta(minutes=minutes),
                    notes="seeded lead",
                )
                db.session.add(lead)
                db.session.flush()
                db.session.add(LeadClientId(client_id=lead_key(lead.id), lead_id=lead.id))
            db.session.commit()
            return shift.id

    return _make_shift


@pytest.fixture
def recent_start():
    """A naive UTC start time one hour ago, for elapsed-time checks."""
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
