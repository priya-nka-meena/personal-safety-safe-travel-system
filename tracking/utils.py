import math
import requests
from django.utils import timezone
from datetime import timedelta
from django.db import transaction

_REVERSE_GEOCODE_CACHE = {}

# ==================== ZONE DETECTION CONFIGURATION (Phase 3) ====================
# GPS validation thresholds
GPS_ACCURACY_THRESHOLD_METERS = 50  # Reject updates with worse accuracy
GPS_STALE_THRESHOLD_SECONDS = 300   # 5 minutes - reject stale updates
GPS_FUTURE_THRESHOLD_SECONDS = 60   # 1 minute - reject future timestamps

# Confirmation logic
CONFIRMATION_REQUIRED = 2            # Number of confirmations needed
CONFIRMATION_TIMEOUT_SECONDS = 300   # 5 minutes - reset candidates after gap
MIN_CONFIRMATION_INTERVAL_SECONDS = 15  # Minimum time between confirmations

# Zone detection
ZONE_TRANSITION_BUFFER_SECONDS = 60  # Window to detect direct zone-to-zone movement
# ================================================================================


def haversine_distance(lat1, lon1, lat2, lon2):
    """
    Calculate the great circle distance between two points on Earth.

    Args:
        lat1, lon1: Latitude and longitude of first point (in decimal degrees)
        lat2, lon2: Latitude and longitude of second point (in decimal degrees)

    Returns:
        Distance in kilometers
    """
    # Convert decimal degrees to radians
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])

    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))

    # Radius of Earth in kilometers
    r = 6371

    return c * r


def _geocode_cache_key(latitude, longitude):
    return f"{round(float(latitude), 4)},{round(float(longitude), 4)}"


def _format_nominatim_name(data):
    address = data.get('address') or {}
    parts = []
    for key in (
        'amenity', 'building', 'university', 'college', 'suburb',
        'neighbourhood', 'village', 'town', 'city', 'state', 'country',
    ):
        value = address.get(key)
        if value and value not in parts:
            parts.append(value)
    if parts:
        return ', '.join(parts[:3])
    display_name = data.get('display_name')
    if display_name:
        parts = [p.strip() for p in display_name.split(',') if p.strip()]
        return ', '.join(parts[:3]) if parts else None
    return None


def reverse_geocode(latitude, longitude):
    """
    Convert latitude/longitude to a human-readable location using Nominatim.
    Results are cached so identical coordinates are not requested repeatedly.
    """
    if latitude is None or longitude is None:
        return None
    try:
        key = _geocode_cache_key(latitude, longitude)
    except (TypeError, ValueError):
        return None
    if key in _REVERSE_GEOCODE_CACHE:
        return _REVERSE_GEOCODE_CACHE[key]
    name = None
    try:
        response = requests.get(
            'https://nominatim.openstreetmap.org/reverse',
            params={'lat': latitude, 'lon': longitude, 'format': 'json'},
            headers={'User-Agent': 'SafeTravelSystem/1.0'},
            timeout=5,
        )
        if response.status_code == 200:
            name = _format_nominatim_name(response.json())
    except Exception as e:
        print(f"Reverse geocoding failed for ({latitude}, {longitude}): {e}")
    if name:
        _REVERSE_GEOCODE_CACHE[key] = name
    return name


def travelled_distance_km(points):
    """Sum consecutive Haversine distances for LocationHistory-like points."""
    if len(points) < 2:
        return 0.0
    total = 0.0
    for i in range(len(points) - 1):
        total += haversine_distance(
            float(points[i].latitude),
            float(points[i].longitude),
            float(points[i + 1].latitude),
            float(points[i + 1].longitude),
        )
    return total


def finalize_session_summary(session, force=False):
    """
    Fill duration, travelled distance, and From/To names from LocationHistory.
    From = first history point (fallback: session start coordinates).
    To = last history point (fallback: current coordinates).
    """
    points = list(session.history.all().order_by('recorded_at'))
    update_fields = []

    if session.started_at and session.ended_at and (force or session.duration is None):
        session.duration = session.ended_at - session.started_at
        update_fields.append('duration')

    if force or session.total_distance is None:
        session.total_distance = travelled_distance_km(points)
        update_fields.append('total_distance')

    if force or not session.start_location_name:
        if points:
            from_lat, from_lon = points[0].latitude, points[0].longitude
        else:
            from_lat, from_lon = session.start_latitude, session.start_longitude
        start_name = reverse_geocode(from_lat, from_lon)
        if start_name:
            session.start_location_name = start_name
            update_fields.append('start_location_name')

    if force or not session.destination_location_name:
        if points:
            to_lat, to_lon = points[-1].latitude, points[-1].longitude
        else:
            to_lat, to_lon = session.current_latitude, session.current_longitude
        dest_name = reverse_geocode(to_lat, to_lon)
        if dest_name:
            session.destination_location_name = dest_name
            update_fields.append('destination_location_name')

    if update_fields:
        session.save(update_fields=update_fields)
    return session


def is_session_expired(session, timeout_minutes=2):
    """
    Check if a session has expired based on last_update_at.

    Args:
        session: TravelSession instance
        timeout_minutes: Minutes of inactivity before considering a session expired

    Returns:
        Boolean indicating if the session is expired
    """
    if session.status != 'ACTIVE':
        return False

    # Skip expiration for automatic sessions (Phase 4)
    if session.creation_mode == 'AUTOMATIC':
        return False

    threshold = timezone.now() - timedelta(minutes=timeout_minutes)
    return session.last_update_at < threshold


def is_automatic_session_stale(session, hours=24):
    """
    Check if an automatic session has exceeded the hard time limit.

    Args:
        session: TravelSession instance
        hours: Hours after which an automatic session is considered stale

    Returns:
        Boolean indicating if the automatic session is stale
    """
    if session.creation_mode != 'AUTOMATIC' or session.status != 'ACTIVE':
        return False
    threshold = timezone.now() - timedelta(hours=hours)
    return session.started_at < threshold


def mark_session_expired(session):
    """
    Mark a session as expired if it has exceeded the timeout threshold.

    Args:
        session: TravelSession instance

    Returns:
        Boolean indicating if the session was marked as expired
    """
    if is_session_expired(session):
        session.status = 'EXPIRED'
        session.ended_at = timezone.now()
        session.save()
        return True
    return False


def detect_zone_state(student, latitude, longitude, accuracy_meters, capture_time, server_time):
    """
    Detect if student is inside/outside safe zones using confirmation logic.

    Args:
        student: CustomUser instance (student)
        latitude, longitude: Current GPS coordinates
        accuracy_meters: GPS accuracy (optional)
        capture_time: Phone's capture timestamp (optional)
        server_time: Server receipt timestamp

    Returns:
        dict: Current zone state or None if zone detection skipped
    """
    from .models import StudentZoneState, ZoneTransitionEvent, StudentLatestLocation, TravelSession, LocationHistory
    from core.models import SafePlace

    # Phase 6: Privacy check - if location sharing is paused, skip zone detection and automatic journey lifecycle
    if student.location_sharing_paused:
        # End active automatic journey if exists (consistent with student_privacy_settings behavior)
        active_auto_session = TravelSession.objects.filter(
            student=student,
            status='ACTIVE',
            creation_mode='AUTOMATIC'
        ).first()

        if active_auto_session:
            active_auto_session.status = 'ENDED'
            active_auto_session.ended_at = server_time
            active_auto_session.ended_reason = 'PRIVACY_DISABLED'
            active_auto_session.save()

        # Phase 6: Do NOT store location when sharing is paused
        return None

    # Privacy check: if auto_journey_enabled is False, skip zone detection
    if not student.auto_journey_enabled:
        # Still store location, but skip zone detection
        StudentLatestLocation.objects.update_or_create(
            student=student,
            defaults={
                'latitude': latitude,
                'longitude': longitude,
                'accuracy_meters': accuracy_meters,
                'capture_time': capture_time or server_time,
            }
        )
        return None

    # Get or create StudentZoneState with row-level locking for concurrency
    zone_state, created = StudentZoneState.objects.select_for_update().get_or_create(
        student=student,
        defaults={
            'zone_status': 'UNKNOWN',
            'last_latitude': latitude,
            'last_longitude': longitude,
            'last_location_accuracy': accuracy_meters,
            'last_location_capture_time': capture_time or server_time,
            'last_location_server_time': server_time,
        }
    )

    # Update last location
    zone_state.last_latitude = latitude
    zone_state.last_longitude = longitude
    zone_state.last_location_accuracy = accuracy_meters
    zone_state.last_location_capture_time = capture_time or server_time
    zone_state.last_location_server_time = server_time

    # Time separation check
    if zone_state.latest_confirmation_time:
        time_since_last = (server_time - zone_state.latest_confirmation_time).total_seconds()
        if time_since_last < MIN_CONFIRMATION_INTERVAL_SECONDS:
            # Too soon after last confirmation, skip
            zone_state.save(update_fields=['last_latitude', 'last_longitude', 'last_location_accuracy',
                                          'last_location_capture_time', 'last_location_server_time'])
            return {
                'status': zone_state.zone_status,
                'safe_place_name': zone_state.current_safe_place.name if zone_state.current_safe_place else None,
                'safe_place_id': str(zone_state.current_safe_place.id) if zone_state.current_safe_place else None,
            }

    # Reset candidates on gap
    if zone_state.latest_confirmation_time:
        time_since_last = (server_time - zone_state.latest_confirmation_time).total_seconds()
        if time_since_last > CONFIRMATION_TIMEOUT_SECONDS:
            zone_state.candidate_safe_place = None
            zone_state.candidate_status = None
            zone_state.confirmation_count = 0
            zone_state.first_confirmation_time = None

    # Get active safe places
    safe_places = SafePlace.objects.filter(
        student=student,
        is_active=True
    )

    # If no active safe places, immediately set OUTSIDE state
    if not safe_places.exists():
        zone_state.zone_status = 'OUTSIDE'
        zone_state.current_safe_place = None
        zone_state.candidate_safe_place = None
        zone_state.candidate_status = None
        zone_state.confirmation_count = 0
        zone_state.first_confirmation_time = None
        zone_state.latest_confirmation_time = None
        zone_state.save(update_fields=[
            'last_latitude', 'last_longitude', 'last_location_accuracy',
            'last_location_capture_time', 'last_location_server_time',
            'current_safe_place', 'zone_status',
            'candidate_safe_place', 'candidate_status', 'confirmation_count',
            'first_confirmation_time', 'latest_confirmation_time'
        ])

        # Store latest location
        StudentLatestLocation.objects.update_or_create(
            student=student,
            defaults={
                'latitude': latitude,
                'longitude': longitude,
                'accuracy_meters': accuracy_meters,
                'capture_time': capture_time or server_time,
            }
        )

        return {
            'status': 'OUTSIDE',
            'safe_place_name': None,
            'safe_place_id': None,
        }

    # Calculate distances and determine immediate state
    closest_place = None
    closest_distance = float('inf')
    immediate_status = 'OUTSIDE'

    for place in safe_places:
        distance_km = haversine_distance(
            float(latitude), float(longitude),
            float(place.latitude), float(place.longitude)
        )
        distance_meters = distance_km * 1000

        # Determine immediate state for this place
        if distance_meters <= place.entry_threshold_meters:
            immediate_status = 'INSIDE'
            if distance_meters < closest_distance:
                closest_distance = distance_meters
                closest_place = place
        elif distance_meters > place.exit_threshold_meters:
            # Outside this place
            pass
        else:
            # In hysteresis zone - maintain previous state for this place
            pass

    # Determine candidate state
    if immediate_status == 'INSIDE' and closest_place:
        candidate_place = closest_place
        candidate_status = 'INSIDE'
    else:
        candidate_place = None
        candidate_status = 'OUTSIDE'

    # Confirmation logic
    current_place_id = zone_state.current_safe_place.id if zone_state.current_safe_place else None
    candidate_place_id = candidate_place.id if candidate_place else None

    # Check if candidate matches current confirmed state (both place and status)
    if candidate_place_id == current_place_id and candidate_status == zone_state.zone_status:
        # Candidate matches current confirmed state - reset candidates
        zone_state.candidate_safe_place = None
        zone_state.candidate_status = None
        zone_state.confirmation_count = 0
        zone_state.first_confirmation_time = None
    else:
        # Candidate differs from current state
        # Check if this is the same candidate as before (for confirmation counting)
        current_candidate_place_id = zone_state.candidate_safe_place.id if zone_state.candidate_safe_place else None
        current_candidate_status = zone_state.candidate_status

        if candidate_place_id == current_candidate_place_id and candidate_status == current_candidate_status:
            # Same candidate - increment confirmation
            zone_state.confirmation_count += 1
            zone_state.latest_confirmation_time = server_time

            if zone_state.confirmation_count >= CONFIRMATION_REQUIRED:
                # CONFIRM TRANSITION
                with transaction.atomic():
                    # Record transition event
                    transition_type = 'ENTRY' if candidate_status == 'INSIDE' else 'EXIT'

                    # For exit, use previous place; for entry, use candidate place
                    event_place = zone_state.current_safe_place if transition_type == 'EXIT' else candidate_place

                    transition_event = None
                    if event_place:
                        transition_event = ZoneTransitionEvent.objects.create(
                            student=student,
                            transition_type=transition_type,
                            safe_place=event_place,
                            latitude=latitude,
                            longitude=longitude,
                            accuracy_meters=accuracy_meters,
                            distance_from_center_meters=closest_distance if closest_place else 0,
                        )

                    # Update zone state
                    zone_state.previous_safe_place = zone_state.current_safe_place
                    zone_state.current_safe_place = candidate_place
                    zone_state.zone_status = candidate_status

                    if transition_type == 'ENTRY':
                        zone_state.last_zone_entry_time = server_time
                    else:
                        zone_state.last_zone_exit_time = server_time

                    # Reset candidates
                    zone_state.candidate_safe_place = None
                    zone_state.candidate_status = None
                    zone_state.confirmation_count = 0
                    zone_state.first_confirmation_time = None

                    # Phase 4: Automatic journey lifecycle management
                    # Use nested transaction/savepoint for session creation to handle IntegrityError
                    try:
                        with transaction.atomic():
                            if transition_type == 'EXIT':
                                # Automatic journey start on confirmed EXIT
                                # Check if student has any active session (manual or automatic)
                                has_active_session = TravelSession.objects.filter(
                                    student=student,
                                    status='ACTIVE'
                                ).exists()

                                if not has_active_session:
                                    # Create automatic journey
                                    auto_session = TravelSession.objects.create(
                                        student=student,
                                        parent=None,
                                        status='ACTIVE',
                                        creation_mode='AUTOMATIC',
                                        start_latitude=latitude,
                                        start_longitude=longitude,
                                        start_location_name=event_place.name if event_place else None
                                    )
                                    # Link transition event to session
                                    if transition_event:
                                        transition_event.travel_session = auto_session
                                        transition_event.save()
                            elif transition_type == 'ENTRY':
                                # Automatic journey end on confirmed ENTRY
                                # Find active automatic session
                                auto_session = TravelSession.objects.filter(
                                    student=student,
                                    status='ACTIVE',
                                    creation_mode='AUTOMATIC'
                                ).first()

                                if auto_session:
                                    # End the automatic journey
                                    auto_session.status = 'ENDED'
                                    auto_session.ended_at = server_time
                                    auto_session.ended_reason = 'ENTRY'
                                    auto_session.destination_latitude = latitude
                                    auto_session.destination_longitude = longitude
                                    auto_session.destination_location_name = event_place.name if event_place else None
                                    auto_session.save()
                                    # Link transition event to session
                                    if transition_event:
                                        transition_event.travel_session = auto_session
                                        transition_event.save()
                                    # Finalize session summary
                                    finalize_session_summary(auto_session, force=True)
                    except Exception as e:
                        # Log error but don't fail zone transition
                        # This handles IntegrityError from concurrent session creation
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.warning(f"Automatic journey lifecycle error for student {student.username}: {e}")
        else:
            # New candidate - reset and start fresh
            zone_state.candidate_safe_place = candidate_place
            zone_state.candidate_status = candidate_status
            zone_state.confirmation_count = 1
            zone_state.first_confirmation_time = server_time
            zone_state.latest_confirmation_time = server_time

    # Save zone state
    update_fields = [
        'last_latitude', 'last_longitude', 'last_location_accuracy',
        'last_location_capture_time', 'last_location_server_time',
        'candidate_safe_place', 'candidate_status', 'confirmation_count',
        'first_confirmation_time', 'latest_confirmation_time',
        'current_safe_place', 'zone_status', 'previous_safe_place',
        'last_zone_entry_time', 'last_zone_exit_time',
    ]
    zone_state.save(update_fields=update_fields)

    # Phase 4: Update active automatic session with live location
    # This ensures parents see live location via existing monitoring APIs
    auto_session = TravelSession.objects.filter(
        student=student,
        status='ACTIVE',
        creation_mode='AUTOMATIC'
    ).first()

    if auto_session:
        auto_session.current_latitude = latitude
        auto_session.current_longitude = longitude
        auto_session.last_update_at = server_time
        auto_session.save(update_fields=['current_latitude', 'current_longitude', 'last_update_at'])

        # Create LocationHistory record for journey statistics
        LocationHistory.objects.create(
            session=auto_session,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=accuracy_meters
        )

    # Phase 4: Lazy cleanup for stale automatic sessions
    # This provides eventual consistency without requiring external scheduler
    stale_sessions = TravelSession.objects.filter(
        student=student,
        status='ACTIVE',
        creation_mode='AUTOMATIC'
    )
    for stale_session in stale_sessions:
        if is_automatic_session_stale(stale_session):
            stale_session.status = 'ENDED'
            stale_session.ended_at = server_time
            stale_session.ended_reason = 'TIMEOUT'
            stale_session.save()

    # Store latest location
    StudentLatestLocation.objects.update_or_create(
        student=student,
        defaults={
            'latitude': latitude,
            'longitude': longitude,
            'accuracy_meters': accuracy_meters,
            'capture_time': capture_time or server_time,
        }
    )

    return {
        'status': zone_state.zone_status,
        'safe_place_name': zone_state.current_safe_place.name if zone_state.current_safe_place else None,
        'safe_place_id': str(zone_state.current_safe_place.id) if zone_state.current_safe_place else None,
        'distance_from_center_meters': closest_distance if closest_place and closest_place == zone_state.current_safe_place else None,
    }
