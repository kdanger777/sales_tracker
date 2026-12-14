import math
import time
from collections import defaultdict
from flask import render_template, request, jsonify
from datetime import datetime, timezone
from sqlalchemy.exc import IntegrityError
from models import db, Shift, Lead, LeadLocation, ShiftLocation, ShiftMap, ensure_timezone_aware

VAGUE_ACCURACY_M = 100  # A reading less certain than this, such as from cell towers, is only a rough area

MAX_MAP_BYTES = 1024 * 1024  # They are usually 100 to 200 KB


def utc_iso(dt):
    """Format a stored UTC datetime with its offset, so browsers read it as UTC."""
    return ensure_timezone_aware(dt).isoformat()


def finite_number(value):
    """The value as a float, or None if it isn't a real number. JSON true and NaN are rejected."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def json_object():
    """The request's JSON body, or an empty dict if it isn't an object."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def parse_location(data):
    """Check a reading sent by the phone. Returns (column values, None) or (None, error message)."""
    latitude = finite_number(data.get('latitude'))
    longitude = finite_number(data.get('longitude'))
    accuracy = finite_number(data.get('accuracy'))
    captured_ms = finite_number(data.get('captured_at'))  # Milliseconds since 1970, from the phone
    if latitude is None or not -90 <= latitude <= 90:
        return None, 'Invalid latitude'
    if longitude is None or not -180 <= longitude <= 180:
        return None, 'Invalid longitude'
    if accuracy is None or accuracy < 0:
        return None, 'Invalid accuracy'
    try:
        captured_at = datetime.fromtimestamp(captured_ms / 1000, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None, 'Invalid captured_at'
    return {
        'latitude': latitude,
        'longitude': longitude,
        'accuracy_m': accuracy,
        'captured_at': captured_at.replace(tzinfo=None),
    }, None


def path_point(kind, location, time):
    """One point of a shift's path. `time` is when it happened, not when the phone took the reading."""
    return {
        'kind': kind,
        'latitude': location.latitude,
        'longitude': location.longitude,
        'accuracy': location.accuracy_m,
        'time': utc_iso(time),
        'vague': location.accuracy_m > VAGUE_ACCURACY_M,
    }


def init_routes(app):
    @app.route('/')
    def index():
        active_shift = Shift.query.filter_by(end_time=None).first()
        return render_template('index.html', active_shift=active_shift)

    @app.route('/api/shift/start', methods=['POST'])
    def start_shift():
        # Check if there's already an active shift
        active_shift = Shift.query.filter_by(end_time=None).first()
        if (active_shift):
            return jsonify({'error': 'Already have an active shift'}), 400
        
        new_shift = Shift()
        db.session.add(new_shift)
        db.session.commit()
        
        return jsonify({
            'shift_id': new_shift.id,
            'start_time': utc_iso(new_shift.start_time)
        })

    @app.route('/api/shift/end', methods=['POST'])
    def end_shift():
        shift_id = request.json.get('shift_id')
        if not isinstance(shift_id, int):
            return jsonify({'error': 'Invalid shift_id'}), 400
        
        shift = Shift.query.get(shift_id)
        if not shift:
            return jsonify({'error': 'Invalid or missing shift_id'}), 400
        
        if shift.end_time is not None:
            return jsonify({'error': 'Shift already ended'}), 400
        
        shift.end_time = datetime.now(timezone.utc)
        db.session.commit()
        
        # The 'duration' value represents the total time of the shift in seconds.
        return jsonify({
            'shift_id': shift.id,
            'duration': shift.duration()
        })

    @app.route('/api/shift/<int:shift_id>/location', methods=['POST'])
    def add_shift_location(shift_id):
        """Attach where the shift started or ended. Sent after the shift itself is saved."""
        if not db.session.get(Shift, shift_id):
            return jsonify({'error': 'Unknown shift'}), 404

        data = json_object()
        kind = data.get('kind')
        if kind not in ShiftLocation.KINDS:
            return jsonify({'error': 'Invalid kind'}), 400
        location, error = parse_location(data)
        if error:
            return jsonify({'error': error}), 400

        db.session.add(ShiftLocation(shift_id=shift_id, kind=kind, **location))
        try:
            db.session.commit()
        except IntegrityError:  # Unique shift_id and kind: this point is already recorded
            db.session.rollback()
            return jsonify({'error': f'Shift already has a location for its {kind}'}), 409
        return jsonify({'shift_id': shift_id, 'kind': kind}), 201

    @app.route('/api/shift/<int:shift_id>/path')
    def get_shift_path(shift_id):
        """Where the shift went: its start, each lead in time order, and its end."""
        shift = db.session.get(Shift, shift_id)
        if not shift:
            return jsonify({'error': 'Unknown shift'}), 404

        ends = {location.kind: location for location in ShiftLocation.query.filter_by(shift_id=shift_id)}
        leads = (
            db.session.query(Lead, LeadLocation)
            .outerjoin(LeadLocation, LeadLocation.lead_id == Lead.id)
            .filter(Lead.shift_id == shift_id)
            .order_by(Lead.timestamp, Lead.id)
            .all()
        )

        points = []
        if 'start' in ends:
            points.append(path_point('start', ends['start'], shift.start_time))
        # Every lead counts towards the numbers, so a lead keeps its number if an earlier one has no location
        for number, (lead, location) in enumerate(leads, start=1):
            if location:
                points.append({**path_point('lead', location, lead.timestamp), 'number': number})
        if 'end' in ends and shift.end_time:
            points.append(path_point('end', ends['end'], shift.end_time))

        return jsonify({
            'shift_id': shift_id,
            'points': points,
            'lead_count': len(leads),
            'leads_without_location': sum(location is None for _, location in leads),
        })

    @app.route('/api/shift/<int:shift_id>/map', methods=['PUT'])
    def save_shift_map(shift_id):
        """Keep the map the browser drew, so it never has to be drawn again."""
        shift = db.session.get(Shift, shift_id)
        if not shift:
            return jsonify({'error': 'Unknown shift'}), 404
        if shift.end_time is None:
            return jsonify({'error': 'Shift has not ended'}), 409

        request.max_content_length = MAX_MAP_BYTES  # Larger ones get a 413
        image = request.get_data()
        if not image.startswith(b'\xff\xd8\xff'):  # How every JPEG begins
            return jsonify({'error': 'Map must be a JPEG image'}), 400

        version = time.time_ns() // 1_000_000
        db.session.merge(ShiftMap(shift_id=shift_id, image=image, version=version))
        db.session.commit()
        return jsonify({'shift_id': shift_id, 'map_version': version})

    @app.route('/api/shift/<int:shift_id>/map')
    def get_shift_map(shift_id):
        shift_map = db.session.get(ShiftMap, shift_id)
        if not shift_map:
            return jsonify({'error': 'No map for this shift'}), 404
        response = app.response_class(shift_map.image, mimetype='image/jpeg')
        # Safe to keep for good, because the page adds the version to the address
        response.headers['Cache-Control'] = 'private, max-age=31536000, immutable'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.route('/api/lead/add', methods=['POST'])
    def add_lead():
        shift_id = request.json.get('shift_id')
        notes = request.json.get('notes', '')
        
        shift = Shift.query.get(shift_id)
        if not shift or shift.end_time:
            return jsonify({'error': 'Invalid shift'}), 400
        
        lead = Lead(shift_id=shift_id, notes=notes, timestamp=datetime.now(timezone.utc))
        db.session.add(lead)
        db.session.commit()
        
        return jsonify({
            'lead_id': lead.id,
            'timestamp': utc_iso(lead.timestamp)
        })

    @app.route('/api/lead/<int:lead_id>/location', methods=['POST'])
    def add_lead_location(lead_id):
        """Attach where the phone was. Sent after the lead is saved, so logging stays instant."""
        if not db.session.get(Lead, lead_id):
            return jsonify({'error': 'Unknown lead'}), 404

        location, error = parse_location(json_object())
        if error:
            return jsonify({'error': error}), 400

        db.session.add(LeadLocation(lead_id=lead_id, **location))
        try:
            db.session.commit()
        except IntegrityError:  # Unique lead_id: this lead already has a location
            db.session.rollback()
            return jsonify({'error': 'Lead already has a location'}), 409
        return jsonify({'lead_id': lead_id}), 201

    @app.route('/api/stats')
    def get_stats():
        # Get all completed shifts
        shifts = Shift.query.filter(Shift.end_time != None).all()
        
        if not shifts:
            return jsonify({
                'avg_leads_per_shift': 0,
                'avg_time_per_lead': 0,
                'total_leads': 0,
                'total_shifts': 0,
                'lead_times': [],
                'shifts': []
            })
        
        # Read every lead at once. Asking for each shift's leads separately took seconds
        # with a few years of shifts.
        lead_times = []
        shift_lead_times = defaultdict(list)
        located_leads = defaultdict(int)
        lead_rows = (
            db.session.query(Lead.shift_id, Lead.timestamp, LeadLocation.id)
            .outerjoin(LeadLocation, LeadLocation.lead_id == Lead.id)
            .order_by(Lead.id)
        )
        for shift_id, timestamp, location_id in lead_rows:
            # The browser groups these by hour, because only it knows the local time zone
            lead_times.append(utc_iso(timestamp))
            shift_lead_times[shift_id].append(lead_times[-1])
            located_leads[shift_id] += location_id is not None
        
        located_ends = {shift_id for shift_id, in db.session.query(ShiftLocation.shift_id)}
        map_versions = dict(db.session.query(ShiftMap.shift_id, ShiftMap.version).all())
        
        total_shifts = len(shifts)
        total_leads = sum(len(shift_lead_times[shift.id]) for shift in shifts)
        total_duration = sum(shift.duration() for shift in shifts)
        
        # Calculate metrics with proper error handling
        avg_leads_per_shift = total_leads / total_shifts if total_shifts > 0 else 0
        avg_time_per_lead = total_duration / total_leads if total_leads > 0 else 0
        
        # Add logging
        app.logger.debug(f"Total duration: {total_duration}, Total leads: {total_leads}")
        app.logger.debug(f"Avg time per lead: {avg_time_per_lead}")
        
        # Format shift data for charts
        shift_data = []
        for shift in shifts:
            shift_data.append({
                'id': shift.id,
                'start_time': utc_iso(shift.start_time),
                'end_time': utc_iso(shift.end_time) if shift.end_time else None,
                'duration': shift.duration(),
                'lead_count': len(shift_lead_times[shift.id]),
                'lead_times': shift_lead_times[shift.id],
                'leads_without_location': len(shift_lead_times[shift.id]) - located_leads[shift.id],
                'has_locations': located_leads[shift.id] > 0 or shift.id in located_ends,
                'map_version': map_versions.get(shift.id)
            })
        
        return jsonify({
            'avg_leads_per_shift': avg_leads_per_shift,
            'avg_time_per_lead': avg_time_per_lead,
            'total_leads': total_leads,
            'total_shifts': total_shifts,
            'lead_times': lead_times,
            'shifts': shift_data
        })

    @app.route('/api/shift/active')
    def get_active_shift():
        active_shift = Shift.query.filter_by(end_time=None).first()
        
        if not active_shift:
            return jsonify({"active_shift": None})
        
        # Fix: Make start_time timezone-aware before subtracting
        start_time = active_shift.start_time
        if start_time.tzinfo is None:
            # Convert naive datetime to timezone-aware
            start_time = start_time.replace(tzinfo=timezone.utc)
        
        # Now both datetimes are timezone-aware
        elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
        
        # Get leads for this shift
        leads_data = []
        for lead in active_shift.leads:
            leads_data.append({
                "id": lead.id,
                "timestamp": utc_iso(lead.timestamp)
            })
        
        return jsonify({
            "active_shift": {
                "id": active_shift.id,
                "start_time": utc_iso(active_shift.start_time),
                "elapsed_seconds": elapsed,
                "leads": leads_data
            }
        })
