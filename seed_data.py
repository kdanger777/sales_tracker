import math
import os
import random
from datetime import datetime, timedelta, timezone
from dateutil import tz
from faker import Faker
from app import create_app
from models import db, Shift, Lead, LeadLocation, ShiftLocation
from sqlalchemy import text

fake = Faker()

EASTERN = tz.gettz("America/New_York")

HISTORY_DAYS = 42

# Fake routes start near here: Times Square, a landmark rather than anyone's real area.
# Set SEED_CENTER=lat,lon in .env to use streets you know.
DEFAULT_CENTER = (40.7580, -73.9855)
METRES_PER_DEGREE = 111320
MISSING_CHANCE = 0.1  # Leads whose location never arrived
VAGUE_CHANCE = 0.05


def seed_center():
    value = os.environ.get("SEED_CENTER")
    if not value:
        return DEFAULT_CENTER
    try:
        latitude, longitude = (float(part) for part in value.split(","))
    except ValueError:
        latitude = longitude = math.nan
    if not (abs(latitude) <= 85 and abs(longitude) <= 180):  # Street maps stop at 85 degrees
        raise SystemExit("Not seeding: SEED_CENTER must look like 40.7580,-73.9855 (latitude,longitude).")
    return latitude, longitude


def move(position, metres):
    """The point this far away in a random direction."""
    latitude, longitude = position
    direction = random.uniform(0, 2 * math.pi)
    return (
        latitude + metres * math.cos(direction) / METRES_PER_DEGREE,
        longitude + metres * math.sin(direction) / (METRES_PER_DEGREE * math.cos(math.radians(latitude))),
    )


def fake_reading(position, time):
    """What a phone at this position might record: off by up to its accuracy, and occasionally vague."""
    accuracy = random.uniform(200, 900) if random.random() < VAGUE_CHANCE else random.uniform(5, 40)
    latitude, longitude = move(position, random.uniform(0, accuracy))
    return {"latitude": latitude, "longitude": longitude, "accuracy_m": accuracy, "captured_at": time}


def add_fake_route(shift, leads, center):
    """Walk from a random spot near the center, 20 to 150 m to each lead in turn and then to the end."""
    position = move(center, random.uniform(0, 1000))
    db.session.add(ShiftLocation(shift_id=shift.id, kind="start", **fake_reading(position, shift.start_time)))
    for lead in sorted(leads, key=lambda lead: lead.timestamp):
        position = move(position, random.uniform(20, 150))
        if random.random() >= MISSING_CHANCE:
            db.session.add(LeadLocation(lead=lead, **fake_reading(position, lead.timestamp)))
    if shift.end_time:
        position = move(position, random.uniform(20, 150))
        db.session.add(ShiftLocation(shift_id=shift.id, kind="end", **fake_reading(position, shift.end_time)))


def seed_data(app=None):
    """Populate the database with fake shifts and leads for testing,
    with roughly 1 shift per day worked.
    Days worked, start times and lead counts are random, with no built-in pattern.
    Each completed shift lasts approx. 3.5 to 4.2 hours, biased towards 4 hours.
    Every shift gets a made-up route, with some leads missing their location."""
    app = app or create_app()
    if not (app.config.get("LOCAL_DEV") or app.config.get("TESTING")):
        raise SystemExit("Not seeding: this would delete every real shift and lead. "
                         "It only runs on your own computer, with LOCAL_DEV=1 in .env.")
    center = seed_center()  # Before anything is deleted, in case it's invalid
    
    with app.app_context():
        # Clear existing data from the tables. Locations, maps and phones' IDs go too: SQLite reuses ids, so
        # leftover ones would attach themselves to the new shifts and leads.
        db.session.execute(text("DELETE FROM lead_location"))
        db.session.execute(text("DELETE FROM shift_location"))
        db.session.execute(text("DELETE FROM shift_map"))
        db.session.execute(text("DELETE FROM lead_client_id"))
        db.session.execute(text("DELETE FROM shift_client_id"))
        db.session.execute(text("DELETE FROM lead"))
        db.session.execute(text("DELETE FROM shift"))
        db.session.commit()
        
        print("Creating fake completed shifts with leads...")
        # Pick different days from the past six weeks, leaving today for the active shift
        days_worked = random.sample(range(1, HISTORY_DAYS + 1), random.randint(20, 30))
        for days_ago in sorted(days_worked, reverse=True):
            # Start each shift between 9am and 2pm Eastern.
            # The database stores UTC, so convert once the local time is chosen.
            base_date = datetime.now(EASTERN) - timedelta(days=days_ago)
            start_hour = random.randint(9, 14)
            local_start = base_date.replace(hour=start_hour, minute=0, second=0, microsecond=0)
            shift_start = local_start.astimezone(timezone.utc)
            
            # Set shift duration between 3.5 to 4.2 hours with a bias towards 4 hours.
            shift_length_hours = random.triangular(3.5, 4.2, 4.0)
            shift_end = shift_start + timedelta(hours=shift_length_hours)
            
            shift = Shift(start_time=shift_start, end_time=shift_end)
            db.session.add(shift)
            db.session.commit()  # Commit to generate an ID for the shift

            # Generate a random number of leads for the shift using triangular distribution
            # with daily goal of 15 and an upper cap of 20 leads.
            num_leads = min(int(random.triangular(5, 21, 15)), 20)
            leads = []
            for _ in range(num_leads):
                total_minutes = int((shift_end - shift_start).total_seconds() // 60)
                lead_time = shift_start + timedelta(minutes=random.randint(0, total_minutes))
                leads.append(Lead(shift_id=shift.id, timestamp=lead_time, notes=fake.sentence()))
            db.session.add_all(leads)
            add_fake_route(shift, leads, center)
            db.session.commit()
        
        print("Creating one active shift with leads...")
        # Create one active shift (no end_time) with a few leads
        now = datetime.now(timezone.utc)
        active_shift_start = now - timedelta(hours=random.randint(1, 3))
        active_shift = Shift(start_time=active_shift_start, end_time=None)
        db.session.add(active_shift)
        db.session.commit()
        
        # Generate a few leads for the active shift using a similar distribution:
        num_leads = min(int(random.triangular(3, 21, 15)), 20)
        leads = []
        for _ in range(num_leads):
            lead_time = active_shift_start + (now - active_shift_start) * random.random()
            leads.append(Lead(shift_id=active_shift.id, timestamp=lead_time, notes=fake.sentence()))
        db.session.add_all(leads)
        add_fake_route(active_shift, leads, center)
        db.session.commit()
        
        print("Database seeded successfully!")

if __name__ == "__main__":
    seed_data()
