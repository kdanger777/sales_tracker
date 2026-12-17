from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone
import logging
import os

db = SQLAlchemy()

class Shift(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    start_time = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    end_time = db.Column(db.DateTime, nullable=True)
    leads = db.relationship('Lead', backref='shift', lazy='dynamic')
    
    def duration(self):
        if self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        else:
            return (datetime.now(timezone.utc) - ensure_timezone_aware(self.start_time)).total_seconds()
    
class Lead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    shift_id = db.Column(db.Integer, db.ForeignKey('shift.id'))
    notes = db.Column(db.Text, nullable=True)
    location = db.relationship('LeadLocation', backref='lead', uselist=False)


class LeadLocation(db.Model):
    """Where the phone was when a lead was logged, for showing a shift's path.

    A separate table rather than columns on Lead: create_all() adds new tables to an
    existing database but never adds columns, and the app has no migrations.
    """
    __tablename__ = 'lead_location'
    id = db.Column(db.Integer, primary_key=True)
    lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), unique=True, nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float, nullable=False)  # Radius in metres; large means vague
    captured_at = db.Column(db.DateTime, nullable=False)  # When the phone took the reading, UTC


class ShiftLocation(db.Model):
    """Where the phone was when a shift started or ended. A separate table for the same
    reason as LeadLocation."""
    __tablename__ = 'shift_location'
    __table_args__ = (db.UniqueConstraint('shift_id', 'kind'),)
    KINDS = ('start', 'end')

    id = db.Column(db.Integer, primary_key=True)
    shift_id = db.Column(db.Integer, db.ForeignKey('shift.id'), nullable=False)
    kind = db.Column(db.String(5), nullable=False)  # One of KINDS
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float, nullable=False)  # Radius in metres; large means vague
    captured_at = db.Column(db.DateTime, nullable=False)  # When the phone took the reading, UTC


class ShiftMap(db.Model):
    """The picture of a finished shift's path, drawn once by the browser. Only /api/shift/<id>/map
    should load the image itself."""
    __tablename__ = 'shift_map'
    shift_id = db.Column(db.Integer, db.ForeignKey('shift.id'), primary_key=True)
    image = db.Column(db.LargeBinary, nullable=False)  # JPEG
    version = db.Column(db.BigInteger, nullable=False)  # When it was saved, in ms. Part of the image's address


class ShiftClientId(db.Model):
    """The random ID a phone gave a shift, so sending it again returns the same shift.
    A separate table for the same reason as LeadLocation."""
    __tablename__ = 'shift_client_id'
    client_id = db.Column(db.String(32), primary_key=True)
    shift_id = db.Column(db.Integer, db.ForeignKey('shift.id'), unique=True, nullable=False)


class LeadClientId(db.Model):
    """The random ID a phone gave a lead, so sending it again can't count it twice."""
    __tablename__ = 'lead_client_id'
    client_id = db.Column(db.String(32), primary_key=True)
    lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), unique=True, nullable=False)


def ensure_timezone_aware(dt):
    """Make sure a datetime has timezone info, adding UTC if missing."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

# Add a function to check database connectivity
def check_db_connection(app):
    """Utility function to verify database connectivity"""
    try:
        with app.app_context():
            # Try a simple query
            Shift.query.first()
            app.logger.info("Database connection successful")
            return True
    except Exception as e:
        app.logger.error(f"Database connection failed: {str(e)}")
        return False
