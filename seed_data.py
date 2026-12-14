import random
from datetime import datetime, timedelta, timezone
from dateutil import tz
from faker import Faker
from app import create_app
from models import db, Shift, Lead
from sqlalchemy import text

fake = Faker()

EASTERN = tz.gettz("America/New_York")

HISTORY_DAYS = 42

def seed_data(app=None):
    """Populate the database with fake shifts and leads for testing,
    with roughly 1 shift per day worked.
    Days worked, start times and lead counts are random, with no built-in pattern.
    Each completed shift lasts approx. 3.5 to 4.2 hours, biased towards 4 hours."""
    app = app or create_app()
    if not (app.config.get("LOCAL_DEV") or app.config.get("TESTING")):
        raise SystemExit("Not seeding: this would delete every real shift and lead. "
                         "It only runs on your own computer, with LOCAL_DEV=1 in .env.")
    
    with app.app_context():
        # Clear existing data from the tables. Locations go too: SQLite reuses ids, so
        # leftover ones would attach themselves to the new shifts and leads.
        db.session.execute(text("DELETE FROM lead_location"))
        db.session.execute(text("DELETE FROM shift_location"))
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
            for _ in range(num_leads):
                total_minutes = int((shift_end - shift_start).total_seconds() // 60)
                lead_time = shift_start + timedelta(minutes=random.randint(0, total_minutes))
                lead = Lead(shift_id=shift.id, timestamp=lead_time, notes=fake.sentence())
                db.session.add(lead)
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
        for _ in range(num_leads):
            lead_time = active_shift_start + (now - active_shift_start) * random.random()
            lead = Lead(shift_id=active_shift.id, timestamp=lead_time, notes=fake.sentence())
            db.session.add(lead)
        db.session.commit()
        
        print("Database seeded successfully!")

if __name__ == "__main__":
    seed_data()
