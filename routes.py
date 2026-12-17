import math
import re
import time
from collections import defaultdict
from flask import render_template, request, jsonify
from datetime import datetime, timedelta, timezone
from sqlalchemy.exc import IntegrityError
from models import (
    db, Shift, Lead, LeadClientId, LeadLocation, ShiftClientId, ShiftLocation, ShiftMap, ensure_timezone_aware,
)

VAGUE_ACCURACY_M = 100  # A reading less certain than this, such as from cell towers, is only a rough area

MAX_MAP_BYTES = 1024 * 1024  # They are usually 100 to 200 KB

CLIENT_ID = re.compile(r'[0-9a-f]{32}')  # The random IDs phones give shifts and leads
CLOCK_SLACK = timedelta(minutes=1)  # Two devices' clocks can differ a little
EARLIEST_TAP = datetime(2025, 1, 1)  # Older than the app, so the phone's clock is wrong
LATEST_TAP = timedelta(days=1)  # Further ahead than this, the phone's clock is wrong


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


def is_client_id(value):
    return isinstance(value, str) and CLIENT_ID.fullmatch(value) is not None


def find_record(model, id_model, id_column, ref):
    """A shift or lead by either the server's number or the random ID its phone gave it."""
    if is_client_id(ref):
        known = db.session.get(id_model, ref)
        return db.session.get(model, getattr(known, id_column)) if known else None
    if isinstance(ref, int) and not isinstance(ref, bool) and abs(ref) < 2 ** 63:
        return db.session.get(model, ref)
    return None


def find_shift(ref):
    return find_record(Shift, ShiftClientId, 'shift_id', ref)


def find_lead(ref):
    return find_record(Lead, LeadClientId, 'lead_id', ref)


def ref_from_url(value):
    """What find_shift and find_lead expect, from part of an address."""
    return int(value) if not is_client_id(value) and value.isdecimal() else value


def parse_tap(data):
    """When it was tapped, as naive UTC, or now if not said. Returns (time, None) or (None, error message)."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if 'tapped_at' not in data:
        return now, None
    tapped_ms = finite_number(data['tapped_at'])
    try:
        tapped_at = datetime.fromtimestamp(tapped_ms / 1000, timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        return None, 'Invalid tapped_at'
    if not EARLIEST_TAP <= tapped_at <= now + LATEST_TAP:
        return None, 'Invalid tapped_at'
    return tapped_at, None


def path_revision(shift):
    """Changes whenever the shift's path does, so a map of an older path isn't kept."""
    leads = Lead.query.filter_by(shift_id=shift.id).count()
    located = LeadLocation.query.join(Lead).filter(Lead.shift_id == shift.id).count()
    ends = ShiftLocation.query.filter_by(shift_id=shift.id).count()
    return f'{leads}-{located}-{ends}'


def forget_map(shift_id):
    """The map is kept for good, so it has to go when its path changes."""
    ShiftMap.query.filter_by(shift_id=shift_id).delete()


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
        data = json_object()
        client_id = data.get('client_id')
        if client_id is not None and not is_client_id(client_id):
            return jsonify({'error': 'Invalid client_id'}), 400

        def started(shift):
            return jsonify({'shift_id': shift.id, 'start_time': utc_iso(shift.start_time)})

        if client_id and (known := find_shift(client_id)):
            return started(known)  # Sent again because the reply was lost

        tapped_at, error = parse_tap(data)
        if error:
            return jsonify({'error': error}), 400
        # A phone only sends an ID for a shift it has already started, maybe without signal.
        # That one is kept even if another is running, because refusing would throw it away.
        if not client_id and Shift.query.filter_by(end_time=None).first():
            return jsonify({'error': 'Already have an active shift'}), 400

        new_shift = Shift(start_time=tapped_at)
        db.session.add(new_shift)
        db.session.flush()
        if client_id:
            db.session.add(ShiftClientId(client_id=client_id, shift_id=new_shift.id))
        try:
            db.session.commit()
        except IntegrityError:  # The same start arrived twice at once
            db.session.rollback()
            return started(find_shift(client_id))
        return started(new_shift)

    @app.route('/api/shift/end', methods=['POST'])
    def end_shift():
        data = json_object()
        ref = data.get('shift_id')
        if not isinstance(ref, int) and not is_client_id(ref):
            return jsonify({'error': 'Invalid shift_id'}), 400

        shift = find_shift(ref)
        if not shift:
            return jsonify({'error': 'Invalid or missing shift_id'}), 400

        if shift.end_time is not None and 'tapped_at' not in data:
            return jsonify({'error': 'Shift already ended'}), 400
        tapped_at, error = parse_tap(data)
        if error:
            return jsonify({'error': error}), 400

        # An end can be sent late or twice. The earliest tap stands, as long as no lead falls after it.
        last_lead = db.session.query(db.func.max(Lead.timestamp)).filter_by(shift_id=shift.id).scalar()
        ended_at = max(filter(None, (tapped_at, shift.start_time, last_lead)))
        if shift.end_time is None or ended_at < shift.end_time:
            shift.end_time = ended_at
            forget_map(shift.id)
            db.session.commit()

        # The 'duration' value represents the total time of the shift in seconds.
        return jsonify({
            'shift_id': shift.id,
            'duration': shift.duration()
        })

    @app.route('/api/shift/<ref>/location', methods=['POST'])
    def add_shift_location(ref):
        """Attach where the shift started or ended. Sent after the shift itself is saved."""
        shift = find_shift(ref_from_url(ref))
        if not shift:
            return jsonify({'error': 'Unknown shift'}), 404
        shift_id = shift.id

        data = json_object()
        kind = data.get('kind')
        if kind not in ShiftLocation.KINDS:
            return jsonify({'error': 'Invalid kind'}), 400
        location, error = parse_location(data)
        if error:
            return jsonify({'error': error}), 400

        db.session.add(ShiftLocation(shift_id=shift_id, kind=kind, **location))
        try:
            db.session.flush()
        except IntegrityError:  # Unique shift_id and kind: this point is already recorded
            db.session.rollback()
            return jsonify({'error': f'Shift already has a location for its {kind}'}), 409
        forget_map(shift_id)
        db.session.commit()
        return jsonify({'shift_id': shift_id, 'kind': kind}), 201

    @app.route('/api/shift/<int:shift_id>/path')
    def get_shift_path(shift_id):
        """Where the shift went: its start, each lead in time order, and its end."""
        shift = db.session.get(Shift, shift_id)
        if not shift:
            return jsonify({'error': 'Unknown shift'}), 404

        revision = path_revision(shift)  # Read first: if the path changes meanwhile, its map is refused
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
            'revision': revision,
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
        db.session.flush()  # Now nothing else can write, so the check below can't go out of date
        drawn_from = request.args.get('revision')
        if drawn_from is not None and drawn_from != path_revision(shift):
            db.session.rollback()
            return jsonify({'error': 'The path has changed since this map was drawn'}), 409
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
        data = json_object()
        client_id = data.get('client_id')
        notes = data.get('notes', '')
        if client_id is not None and not is_client_id(client_id):
            return jsonify({'error': 'Invalid client_id'}), 400

        def added(lead):
            return jsonify({'lead_id': lead.id, 'shift_id': lead.shift_id, 'timestamp': utc_iso(lead.timestamp)})

        if client_id and (known := find_lead(client_id)):
            return added(known)  # Sent again because the reply was lost

        shift = find_shift(data.get('shift_id'))
        if not shift:
            return jsonify({'error': 'Invalid shift'}), 400
        tapped_at, error = parse_tap(data)
        if error:
            return jsonify({'error': error}), 400
        if tapped_at < shift.start_time - CLOCK_SLACK:
            return jsonify({'error': 'Lead is from before the shift started'}), 400
        tapped_at = max(tapped_at, shift.start_time)
        # A lead may arrive after its shift ended, but must have been tapped during it
        if shift.end_time and tapped_at > shift.end_time:
            return jsonify({'error': 'Invalid shift'}), 400

        lead = Lead(shift_id=shift.id, notes=notes if isinstance(notes, str) else '', timestamp=tapped_at)
        db.session.add(lead)
        db.session.flush()
        if client_id:
            db.session.add(LeadClientId(client_id=client_id, lead_id=lead.id))
        try:
            forget_map(lead.shift_id)
            db.session.commit()
        except IntegrityError:  # The same lead arrived twice at once
            db.session.rollback()
            return added(find_lead(client_id))
        return added(lead)

    @app.route('/api/lead/<ref>/location', methods=['POST'])
    def add_lead_location(ref):
        """Attach where the phone was. Sent after the lead is saved, so logging stays instant."""
        lead = find_lead(ref_from_url(ref))
        if not lead:
            return jsonify({'error': 'Unknown lead'}), 404
        lead_id, shift_id = lead.id, lead.shift_id

        location, error = parse_location(json_object())
        if error:
            return jsonify({'error': error}), 400

        db.session.add(LeadLocation(lead_id=lead_id, **location))
        try:
            db.session.flush()
        except IntegrityError:  # Unique lead_id: this lead already has a location
            db.session.rollback()
            return jsonify({'error': 'Lead already has a location'}), 409
        forget_map(shift_id)
        db.session.commit()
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
        # Newest first. There is more than one if a shift was started without signal while another ran.
        running = Shift.query.filter_by(end_time=None).order_by(Shift.start_time.desc(), Shift.id.desc()).all()
        if not running:
            return jsonify({"active_shift": None})

        now = datetime.now(timezone.utc)
        client_ids = dict(
            db.session.query(ShiftClientId.shift_id, ShiftClientId.client_id)
            .filter(ShiftClientId.shift_id.in_([shift.id for shift in running]))
        )
        leads = defaultdict(list)
        lead_rows = (
            db.session.query(Lead, LeadClientId.client_id)
            .outerjoin(LeadClientId, LeadClientId.lead_id == Lead.id)
            .filter(Lead.shift_id.in_([shift.id for shift in running]))
            .order_by(Lead.timestamp, Lead.id)
        )
        for lead, client_id in lead_rows:
            leads[lead.shift_id].append({"id": lead.id, "client_id": client_id, "timestamp": utc_iso(lead.timestamp)})

        active_shifts = [{
            "id": shift.id,
            "client_id": client_ids.get(shift.id),
            "start_time": utc_iso(shift.start_time),
            "elapsed_seconds": max(0, (now - ensure_timezone_aware(shift.start_time)).total_seconds()),
            "leads": leads[shift.id],
        } for shift in running]
        return jsonify({"active_shift": active_shifts[0], "active_shifts": active_shifts})
