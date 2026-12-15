from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from django.contrib.auth import authenticate, login as django_login, logout as django_logout
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from .models import CustomUser, SOSAlert, TravelSession as CoreTravelSession, LiveLocation, StudentParentLink, SafePlace
from tracking.models import TravelSession
from .serializers import (
    CustomUserSerializer,
    LoginSerializer,
    SOSAlertSerializer,
    TravelSessionSerializer,
    LiveLocationSerializer,
    LinkStudentSerializer,
    SafePlaceSerializer,
    SafePlaceCreateSerializer,
    SafePlaceUpdateSerializer,
)
from .geocoding import forward_geocode, GeocodingError, GeocodingRateLimitError, GeocodingNotFoundError

# ==================== SYSTEM ARCHITECTURE ====================
# This system is organized into five core modules:
# 1. Student Live Tracking (dynamic GPS stream) - tracking.TravelSession, tracking.LocationHistory
# 2. Parent Home Location (static reference) - CustomUser.parent_home_latitude/longitude
# 3. SOS System (event-based emergency lifecycle) - core.SOSAlert with resolution fields
# 4. Travel History (time-series location logs) - core.LiveLocation (legacy), tracking.LocationHistory
# 5. Safe Place Management (automatic journey tracking) - core.SafePlace
# =============================================================


# ==================== AUTHENTICATION APIs ====================

@api_view(['POST'])
@permission_classes([AllowAny])
def student_register(request):
    """
    POST: Register a new student user
    """
    serializer = CustomUserSerializer(data=request.data)
    if serializer.is_valid():
        # Ensure role is STUDENT
        if serializer.validated_data.get('role') != 'STUDENT':
            serializer.validated_data['role'] = 'STUDENT'

        user = serializer.save()
        return Response({
            'success': True,
            'message': 'Student registered successfully',
            'user_id': user.id,
            'role': user.role,
            'username': user.username
        }, status=status.HTTP_201_CREATED)
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([AllowAny])
def parent_register(request):
    """
    POST: Register a new parent user
    """
    serializer = CustomUserSerializer(data=request.data)
    if serializer.is_valid():
        # Ensure role is PARENT
        if serializer.validated_data.get('role') != 'PARENT':
            serializer.validated_data['role'] = 'PARENT'

        user = serializer.save()
        return Response({
            'success': True,
            'message': 'Parent registered successfully',
            'user_id': user.id,
            'role': user.role,
            'username': user.username
        }, status=status.HTTP_201_CREATED)
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([AllowAny])
def login(request):
    """
    POST: Login with username/email and password
    """
    serializer = LoginSerializer(data=request.data)
    if serializer.is_valid():
        username = serializer.validated_data['username']
        password = serializer.validated_data['password']

        # Try to authenticate with username
        user = authenticate(username=username, password=password)

        # If not found, try with email
        if user is None:
            try:
                user_obj = CustomUser.objects.get(email=username)
                user = authenticate(username=user_obj.username, password=password)
            except CustomUser.DoesNotExist:
                pass

        if user is not None:
            # Establish Django session so SessionAuthentication works for API calls
            django_login(request, user)
            return Response({
                'success': True,
                'message': 'Login successful',
                'user_id': user.id,
                'role': user.role,
                'username': user.username,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
            }, status=status.HTTP_200_OK)
        else:
            return Response({
                'success': False,
                'message': 'Invalid credentials'
            }, status=status.HTTP_401_UNAUTHORIZED)

    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def auth_csrf(request):
    """Set CSRF cookie for the SPA; required for session-authenticated POST requests."""
    return Response({'detail': 'ok'})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout_view(request):
    django_logout(request)
    return Response({'success': True, 'message': 'Logged out'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def auth_me(request):
    """Return the current session user (validates session cookie)."""
    user = request.user
    payload = {
        'authenticated': True,
        'user_id': user.id,
        'username': user.username,
        'email': user.email,
        'role': user.role,
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
    }
    if user.role == 'STUDENT':
        payload['invite_code'] = user.invite_code
        payload['linked_parents_count'] = user.parent_links.count()
        # Phase 6: Include privacy settings for student dashboard initialization
        payload['location_sharing_paused'] = user.location_sharing_paused
        payload['auto_journey_enabled'] = user.auto_journey_enabled
    return Response(payload)


def _find_student_by_identifier(identifier):
    """Resolve a student by numeric ID, email, or invite code."""
    identifier = (identifier or '').strip()
    if not identifier:
        return None

    if identifier.isdigit():
        student = CustomUser.objects.filter(id=int(identifier), role='STUDENT').first()
        if student:
            return student

    student = CustomUser.objects.filter(
        Q(email__iexact=identifier) | Q(invite_code__iexact=identifier),
        role='STUDENT',
    ).first()
    return student


# ==================== SOS ALERT APIs ====================
# MODULE 3: SOS System (event-based emergency lifecycle)

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def sos_alert_list_create(request):
    """
    GET: Retrieve all SOS alerts for the authenticated user
    POST: Create a new SOS alert
    """
    if request.method == 'GET':
        # Students see their own alerts, parents see alerts from linked students
        if request.user.role == 'STUDENT':
            alerts = SOSAlert.objects.filter(student=request.user)
        elif request.user.role == 'PARENT':
            student_ids = request.user.student_links.values_list('student_id', flat=True)
            alerts = SOSAlert.objects.filter(student_id__in=student_ids)
        elif request.user.is_staff:
            alerts = SOSAlert.objects.all()
        else:
            alerts = SOSAlert.objects.none()

        serializer = SOSAlertSerializer(alerts, many=True)
        return Response(serializer.data)

    elif request.method == 'POST':
        # Only students can create SOS alerts
        if request.user.role != 'STUDENT':
            return Response({
                'success': False,
                'message': 'Only students can create SOS alerts'
            }, status=status.HTTP_403_FORBIDDEN)

        serializer = SOSAlertSerializer(data=request.data)
        if serializer.is_valid():
            # Get active travel session if exists
            active_session = TravelSession.objects.filter(
                student=request.user,
                status='ACTIVE'
            ).first()

            # Create SOS alert with HIGH danger level
            alert = serializer.save(
                student=request.user,
                travel_session=active_session,
                danger_level=3,
                is_active=True,
            )

            return Response(serializer.data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sos_alert_resolve(request, alert_id):
    """
    POST: Mark an SOS alert as resolved
    Only parents or admins can resolve SOS alerts
    """
    # Only parents and admins can resolve alerts
    if request.user.role not in ['PARENT'] and not request.user.is_staff:
        return Response({
            'success': False,
            'message': 'Only parents or admins can resolve SOS alerts'
        }, status=status.HTTP_403_FORBIDDEN)

    try:
        alert = SOSAlert.objects.get(id=alert_id)
    except SOSAlert.DoesNotExist:
        return Response({
            'success': False,
            'message': 'SOS alert not found'
        }, status=status.HTTP_404_NOT_FOUND)

    # If parent, verify they are linked to the student
    if request.user.role == 'PARENT':
        if not StudentParentLink.objects.filter(
            parent=request.user,
            student=alert.student
        ).exists():
            return Response({
                'success': False,
                'message': 'You are not linked to this student'
            }, status=status.HTTP_403_FORBIDDEN)

    # Mark as resolved
    alert.is_resolved = True
    alert.resolved_at = timezone.now()
    alert.resolved_by = request.user
    alert.save()

    serializer = SOSAlertSerializer(alert)
    return Response({
        'success': True,
        'message': 'SOS alert resolved successfully',
        'alert': serializer.data
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sos_alert_cancel(request, alert_id):
    """
    POST: Cancel an SOS alert (by the student who created it)
    Only students can cancel their own SOS alerts
    """
    # Only students can cancel alerts
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can cancel SOS alerts'
        }, status=status.HTTP_403_FORBIDDEN)

    try:
        alert = SOSAlert.objects.get(id=alert_id)
    except SOSAlert.DoesNotExist:
        return Response({
            'success': False,
            'message': 'SOS alert not found'
        }, status=status.HTTP_404_NOT_FOUND)

    # Verify the alert belongs to the student
    if alert.student != request.user:
        return Response({
            'success': False,
            'message': 'You can only cancel your own SOS alerts'
        }, status=status.HTTP_403_FORBIDDEN)

    # Mark as cancelled
    alert.is_active = False
    alert.cancelled_at = timezone.now()
    alert.cancelled_by = request.user
    alert.save()

    serializer = SOSAlertSerializer(alert)
    return Response({
        'success': True,
        'message': 'SOS alert cancelled successfully',
        'alert': serializer.data
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sos_alert_history(request):
    """
    GET: Retrieve SOS alert history for the authenticated user
    Students see their own alerts, parents see alerts from linked students
    """
    if request.user.role == 'STUDENT':
        alerts = SOSAlert.objects.filter(student=request.user)
    elif request.user.role == 'PARENT':
        student_ids = request.user.student_links.values_list('student_id', flat=True)
        alerts = SOSAlert.objects.filter(student_id__in=student_ids)
    elif request.user.is_staff:
        alerts = SOSAlert.objects.all()
    else:
        alerts = SOSAlert.objects.none()

    serializer = SOSAlertSerializer(alerts, many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)


# ==================== TRAVEL APIs ====================

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def travel_start(request):
    """
    POST: Start a new travel session
    Only students can start travel sessions
    """
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can start travel sessions'
        }, status=status.HTTP_403_FORBIDDEN)

    # Check if there's an active session in the new tracking model
    active_session = TravelSession.objects.filter(
        student=request.user,
        status='ACTIVE'
    ).first()

    if active_session:
        return Response({
            'success': False,
            'message': 'An active travel session already exists',
            'session_id': str(active_session.id)
        }, status=status.HTTP_400_BAD_REQUEST)

    # Get current location for start
    start_latitude = request.data.get('start_latitude')
    start_longitude = request.data.get('start_longitude')

    if not start_latitude or not start_longitude:
        return Response({
            'success': False,
            'message': 'start_latitude and start_longitude are required'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Get parent if provided
    parent_id = request.data.get('parent_id')
    parent = None
    if parent_id:
        try:
            from core.models import StudentParentLink
            parent = CustomUser.objects.get(id=parent_id, role='PARENT')
            # Verify parent is linked to student
            if not StudentParentLink.objects.filter(
                student=request.user,
                parent=parent
            ).exists():
                return Response({
                    'success': False,
                    'message': 'Parent is not linked to this student'
                }, status=status.HTTP_400_BAD_REQUEST)
        except CustomUser.DoesNotExist:
            return Response({
                'success': False,
                'message': 'Parent not found'
            }, status=status.HTTP_404_NOT_FOUND)

    # Create new travel session using tracking.TravelSession
    session = TravelSession.objects.create(
        student=request.user,
        parent=parent,
        start_latitude=start_latitude,
        start_longitude=start_longitude,
        destination_latitude=request.data.get('destination_latitude'),
        destination_longitude=request.data.get('destination_longitude'),
        status='ACTIVE'
    )

    return Response({
        'success': True,
        'message': 'Travel session started',
        'session_id': str(session.id),
        'status': session.status,
        'started_at': session.started_at.isoformat()
    }, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def travel_stop(request):
    """
    POST: Stop the active travel session
    Only students can stop their own travel sessions
    """
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can stop travel sessions'
        }, status=status.HTTP_403_FORBIDDEN)

    # Get active session from tracking model
    active_session = TravelSession.objects.filter(
        student=request.user,
        status='ACTIVE'
    ).first()

    if not active_session:
        return Response({
            'success': False,
            'message': 'No active travel session found'
        }, status=status.HTTP_404_NOT_FOUND)

    # Stop the session
    active_session.status = 'ENDED'
    active_session.ended_at = timezone.now()
    active_session.save()
    from tracking.utils import finalize_session_summary
    finalize_session_summary(active_session, force=True)

    return Response({
        'success': True,
        'message': 'Travel session stopped',
        'session_id': str(active_session.id)
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def location_update(request):
    """
    POST: Update live location during travel session
    Only students can update their location
    """
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can update location'
        }, status=status.HTTP_403_FORBIDDEN)

    # Get active travel session from tracking model
    active_session = TravelSession.objects.filter(
        student=request.user,
        status='ACTIVE'
    ).first()

    if not active_session:
        return Response({
            'success': False,
            'message': 'No active travel session found. Please start a travel session first.'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Update current location on session and add to history
    from tracking.models import LocationHistory
    from django.db import transaction

    latitude = request.data.get('latitude')
    longitude = request.data.get('longitude')

    if not latitude or not longitude:
        return Response({
            'success': False,
            'message': 'latitude and longitude are required'
        }, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        # Update current location on session
        active_session.current_latitude = latitude
        active_session.current_longitude = longitude
        active_session.last_update_at = timezone.now()
        active_session.save()

        # Add to history
        LocationHistory.objects.create(
            session=active_session,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=request.data.get('accuracy_meters')
        )

    return Response({
        'success': True,
        'message': 'Location updated successfully',
        'current_latitude': float(active_session.current_latitude),
        'current_longitude': float(active_session.current_longitude),
        'recorded_at': active_session.last_update_at.isoformat()
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_location_update(request):
    """
    POST: Update student location for zone detection (Phase 3)
    Session-independent - works without active TravelSession
    Only students can update their location
    """
    # Import zone detection configuration
    from tracking.utils import GPS_ACCURACY_THRESHOLD_METERS, GPS_FUTURE_THRESHOLD_SECONDS, GPS_STALE_THRESHOLD_SECONDS

    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can update location'
        }, status=status.HTTP_403_FORBIDDEN)

    # Phase 6: Privacy check - if location sharing is paused, reject location updates
    if request.user.location_sharing_paused:
        return Response({
            'success': False,
            'message': 'Location sharing is paused',
            'code': 'LOCATION_SHARING_PAUSED'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Validate required fields
    latitude = request.data.get('latitude')
    longitude = request.data.get('longitude')

    if not latitude or not longitude:
        return Response({
            'success': False,
            'message': 'latitude and longitude are required'
        }, status=status.HTTP_400_BAD_REQUEST)

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except ValueError:
        return Response({
            'success': False,
            'message': 'Invalid coordinates format'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Validate coordinate ranges
    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        return Response({
            'success': False,
            'message': 'Coordinates out of valid range'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Get optional fields
    accuracy_meters = request.data.get('accuracy_meters')
    capture_time_str = request.data.get('capture_time')

    # Parse capture time if provided
    capture_time = None
    if capture_time_str:
        try:
            from datetime import datetime
            capture_time = datetime.fromisoformat(capture_time_str.replace('Z', '+00:00'))
            if capture_time.tzinfo is None:
                capture_time = capture_time.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            capture_time = None

    server_time = timezone.now()

    # GPS accuracy validation
    if accuracy_meters is not None:
        try:
            accuracy_meters = float(accuracy_meters)
        except ValueError:
            return Response({
                'success': False,
                'message': 'Invalid accuracy_meters format'
            }, status=status.HTTP_400_BAD_REQUEST)

        if accuracy_meters > GPS_ACCURACY_THRESHOLD_METERS:
            # Poor accuracy - store location but skip zone detection
            from tracking.models import StudentLatestLocation

            StudentLatestLocation.objects.update_or_create(
                student=request.user,
                defaults={
                    'latitude': latitude,
                    'longitude': longitude,
                    'accuracy_meters': accuracy_meters,
                    'capture_time': capture_time or server_time,
                }
            )

            return Response({
                'success': True,
                'message': 'Location updated (accuracy too poor for zone detection)',
                'location': {
                    'latitude': latitude,
                    'longitude': longitude,
                    'accuracy_meters': accuracy_meters,
                    'server_time': server_time.isoformat()
                },
                'zone_state': None
            }, status=status.HTTP_200_OK)

    # Timestamp validation
    if capture_time:
        # Reject future timestamps
        time_diff = (capture_time - server_time).total_seconds()
        if time_diff > GPS_FUTURE_THRESHOLD_SECONDS:
            return Response({
                'success': False,
                'message': 'Capture time is in the future'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Reject stale timestamps
        if time_diff < -GPS_STALE_THRESHOLD_SECONDS:
            return Response({
                'success': False,
                'message': 'Capture time is too old (stale)'
            }, status=status.HTTP_400_BAD_REQUEST)

    # Import zone detection utility
    from tracking.utils import detect_zone_state

    # Perform zone detection
    zone_state = detect_zone_state(
        student=request.user,
        latitude=latitude,
        longitude=longitude,
        accuracy_meters=accuracy_meters,
        capture_time=capture_time,
        server_time=server_time
    )

    # Build response
    response_data = {
        'success': True,
        'message': 'Location updated successfully',
        'location': {
            'latitude': latitude,
            'longitude': longitude,
            'accuracy_meters': accuracy_meters,
            'server_time': server_time.isoformat()
        }
    }

    if zone_state is not None:
        response_data['zone_state'] = zone_state
    else:
        response_data['zone_state'] = None
        response_data['message'] = 'Location updated (zone detection disabled)'

    return Response(response_data, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_privacy_settings(request):
    """
    POST: Update student privacy settings (Phase 4)
    Body: { location_sharing_paused?, auto_journey_enabled? }
    Only students can update their own privacy settings
    Ends active automatic journey when automatic tracking is disabled
    """
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can update privacy settings'
        }, status=status.HTTP_403_FORBIDDEN)

    from tracking.models import TravelSession

    # Get current values
    location_sharing_paused = request.data.get('location_sharing_paused')
    auto_journey_enabled = request.data.get('auto_journey_enabled')

    # Handle string boolean values only from form data (not JSON)
    # JSON requests should send actual boolean types
    content_type = request.content_type or ''
    if 'application/json' not in content_type:
        if isinstance(location_sharing_paused, str):
            if location_sharing_paused.lower() == 'true':
                location_sharing_paused = True
            elif location_sharing_paused.lower() == 'false':
                location_sharing_paused = False
        if isinstance(auto_journey_enabled, str):
            if auto_journey_enabled.lower() == 'true':
                auto_journey_enabled = True
            elif auto_journey_enabled.lower() == 'false':
                auto_journey_enabled = False

    # Validate input types
    if location_sharing_paused is not None and not isinstance(location_sharing_paused, bool):
        return Response({
            'success': False,
            'message': 'location_sharing_paused must be a boolean'
        }, status=status.HTTP_400_BAD_REQUEST)

    if auto_journey_enabled is not None and not isinstance(auto_journey_enabled, bool):
        return Response({
            'success': False,
            'message': 'auto_journey_enabled must be a boolean'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Check if automatic tracking is being disabled
    auto_tracking_disabled = False
    if auto_journey_enabled is not None and not auto_journey_enabled and request.user.auto_journey_enabled:
        auto_tracking_disabled = True
    # Phase 6: End active automatic journey when location sharing is paused (transitioning from False to True)
    if location_sharing_paused is not None and location_sharing_paused and not request.user.location_sharing_paused:
        auto_tracking_disabled = True

    # Update settings
    if location_sharing_paused is not None:
        request.user.location_sharing_paused = location_sharing_paused
    if auto_journey_enabled is not None:
        request.user.auto_journey_enabled = auto_journey_enabled
    request.user.save()

    # Phase 4: End active automatic journey if automatic tracking is disabled
    if auto_tracking_disabled:
        active_auto_session = TravelSession.objects.filter(
            student=request.user,
            status='ACTIVE',
            creation_mode='AUTOMATIC'
        ).first()

        if active_auto_session:
            active_auto_session.status = 'ENDED'
            active_auto_session.ended_at = timezone.now()
            active_auto_session.ended_reason = 'PRIVACY_DISABLED'
            active_auto_session.save()

    return Response({
        'success': True,
        'location_sharing_paused': request.user.location_sharing_paused,
        'auto_journey_enabled': request.user.auto_journey_enabled,
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def travel_status(request):
    """Current travel session and latest location for the authenticated student."""
    if request.user.role != 'STUDENT':
        return Response({
            'success': False,
            'message': 'Only students can access travel status',
        }, status=status.HTTP_403_FORBIDDEN)

    active_session = TravelSession.objects.filter(
        student=request.user,
        status='ACTIVE',
    ).first()

    latest = None
    if active_session:
        # Check if session is stale (expired)
        from tracking.utils import is_session_expired
        if is_session_expired(active_session):
            active_session = None
        else:
            # Get location from the session's current location
            if active_session.current_latitude and active_session.current_longitude:
                latest = {
                    'latitude': float(active_session.current_latitude),
                    'longitude': float(active_session.current_longitude),
                    'timestamp': active_session.last_update_at.isoformat(),
                }

    return Response({
        'success': True,
        'travel_active': active_session is not None,
        'session_id': str(active_session.id) if active_session else None,
        'session_started_at': active_session.started_at.isoformat() if active_session else None,
        'latest_location': latest,
    })


# ==================== PARENT MONITORING ====================

# Parent Home Location Management (Static reference point for student tracking)

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def parent_home_location(request):
    """
    GET: Retrieve parent's home location (static reference point)
    POST: Update parent's home location
    Only parents can access their home location
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can access home location'
        }, status=status.HTTP_403_FORBIDDEN)

    if request.method == 'GET':
        return Response({
            'success': True,
            'home_latitude': float(request.user.parent_home_latitude) if request.user.parent_home_latitude else None,
            'home_longitude': float(request.user.parent_home_longitude) if request.user.parent_home_longitude else None,
        }, status=status.HTTP_200_OK)

    elif request.method == 'POST':
        latitude = request.data.get('latitude')
        longitude = request.data.get('longitude')

        if not latitude or not longitude:
            return Response({
                'success': False,
                'message': 'latitude and longitude are required'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except ValueError:
            return Response({
                'success': False,
                'message': 'Invalid coordinates format'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Validate coordinate ranges
        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            return Response({
                'success': False,
                'message': 'Coordinates out of valid range'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Update parent's home location
        request.user.parent_home_latitude = latitude
        request.user.parent_home_longitude = longitude
        request.user.save()

        return Response({
            'success': True,
            'message': 'Home location updated successfully',
            'home_latitude': latitude,
            'home_longitude': longitude
        }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def parent_monitoring(request):
    """
    Linked students, travel status, and latest live location for the authenticated parent.
    Enhanced with Phase 3 (zone detection) and Phase 4 (automatic journeys) integration.
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can access this resource',
        }, status=status.HTTP_403_FORBIDDEN)

    from tracking.models import StudentZoneState, StudentLatestLocation
    from tracking.utils import is_session_expired, GPS_STALE_THRESHOLD_SECONDS

    links = StudentParentLink.objects.filter(parent=request.user).select_related('student')
    students_payload = []
    online_threshold = timezone.now() - timezone.timedelta(minutes=2)
    stale_threshold = timezone.now() - timezone.timedelta(seconds=GPS_STALE_THRESHOLD_SECONDS)

    for link in links:
        student = link.student

        # Get active session
        active_session = TravelSession.objects.filter(
            student=student,
            status='ACTIVE',
        ).first()

        # Check session expiration (only for manual sessions, automatic sessions don't expire)
        if active_session:
            if active_session.creation_mode == 'MANUAL' and is_session_expired(active_session):
                active_session = None

        # Get zone state
        zone_state = StudentZoneState.objects.filter(student=student).first()

        # Determine zone state staleness
        zone_state_stale = False
        if zone_state and zone_state.last_location_server_time:
            zone_state_stale = zone_state.last_location_server_time < stale_threshold
        elif zone_state:
            zone_state_stale = True  # No timestamp means stale

        # Get latest location (primary source)
        latest_location = StudentLatestLocation.objects.filter(student=student).first()

        # Fallback to active manual session location if StudentLatestLocation missing
        location_source = None
        location_timestamp = None
        location_is_stale = False

        # Calculate staleness from available location data (before privacy check)
        if latest_location:
            if latest_location.server_time:
                location_timestamp = latest_location.server_time
                location_is_stale = latest_location.server_time < stale_threshold
        elif active_session and active_session.current_latitude and active_session.current_longitude:
            if active_session.last_update_at:
                location_timestamp = active_session.last_update_at
                location_is_stale = active_session.last_update_at < stale_threshold

        # Also consider zone state staleness for overall staleness indicator
        if zone_state_stale:
            location_is_stale = True

        # Now build the location response (apply privacy)
        if student.location_sharing_paused:
            # Privacy: hide location but keep staleness indicator
            latest = None
        elif latest_location:
            latest = {
                'latitude': float(latest_location.latitude),
                'longitude': float(latest_location.longitude),
                'timestamp': latest_location.server_time.isoformat() if latest_location.server_time else None,
            }
        elif active_session and active_session.current_latitude and active_session.current_longitude:
            latest = {
                'latitude': float(active_session.current_latitude),
                'longitude': float(active_session.current_longitude),
                'timestamp': active_session.last_update_at.isoformat() if active_session.last_update_at else None,
            }
        else:
            latest = None

        # Determine is_online based on location freshness
        is_online = False
        if location_timestamp:
            is_online = location_timestamp >= online_threshold

        # Determine location status
        location_status = 'unknown'
        location_status_display = 'Unknown'
        current_safe_place_info = None

        if student.location_sharing_paused:
            location_status = 'location_unavailable'
            location_status_display = 'Location Unavailable'
        elif not latest_location and not active_session:
            location_status = 'location_unavailable'
            location_status_display = 'Location Unavailable'
        elif zone_state_stale or not zone_state:
            location_status = 'unknown'
            location_status_display = 'Unknown'
        elif zone_state.zone_status == 'INSIDE' and zone_state.current_safe_place:
            place_name = zone_state.current_safe_place.name.lower()
            if place_name == 'home':
                location_status = 'at_home'
                location_status_display = 'At Home'
            elif place_name == 'college':
                location_status = 'at_college'
                location_status_display = 'At College'
            else:
                location_status = 'at_safe_place'
                location_status_display = f'At {zone_state.current_safe_place.name}'
            current_safe_place_info = {
                'id': str(zone_state.current_safe_place.id),
                'name': zone_state.current_safe_place.name  # Preserve original case
            }
        elif zone_state.zone_status == 'OUTSIDE':
            if active_session:
                # Travelling
                if active_session.start_location_name and active_session.destination_location_name:
                    origin = active_session.start_location_name
                    destination = active_session.destination_location_name
                    location_status = f'travelling_from_{origin.lower().replace(" ", "_")}_to_{destination.lower().replace(" ", "_")}'
                    location_status_display = f'Travelling from {origin} to {destination}'
                else:
                    location_status = 'travelling'
                    location_status_display = 'Travelling'
            else:
                location_status = 'outside_safe_places'
                location_status_display = 'Outside Safe Places'
        elif zone_state.zone_status == 'UNKNOWN':
            location_status = 'unknown'
            location_status_display = 'Unknown'

        # Build active journey info
        active_journey = None
        if active_session:
            active_journey = {
                'creation_mode': active_session.creation_mode,
                'started_at': active_session.started_at.isoformat() if active_session.started_at else None,
                'start_location_name': active_session.start_location_name,
                'destination_location_name': active_session.destination_location_name,
            }

        # Get last ended journey (within 24 hours)
        last_ended_journey = None
        ended_threshold = timezone.now() - timezone.timedelta(hours=24)
        recent_ended = TravelSession.objects.filter(
            student=student,
            status='ENDED',
            ended_at__gte=ended_threshold
        ).order_by('-ended_at').first()
        if recent_ended:
            last_ended_journey = {
                'ended_at': recent_ended.ended_at.isoformat() if recent_ended.ended_at else None,
                'ended_reason': recent_ended.ended_reason,
                'creation_mode': recent_ended.creation_mode,
            }

        students_payload.append({
            # Existing fields (preserved for backward compatibility)
            'link_id': link.id,
            'student_id': student.id,
            'username': student.username,
            'full_name': student.get_full_name() or student.username,
            'travel_active': active_session is not None,
            'is_online': is_online,
            'session_id': str(active_session.id) if active_session else None,
            'session_started_at': active_session.started_at.isoformat() if active_session else None,
            'latest_location': latest,
            'home_latitude': float(student.home_latitude) if student.home_latitude else None,
            'home_longitude': float(student.home_longitude) if student.home_longitude else None,

            # NEW: Phase 5 fields
            'location_status': location_status,
            'location_status_display': location_status_display,
            'last_location_update_at': location_timestamp.isoformat() if location_timestamp else None,
            'location_is_stale': location_is_stale,
            'active_journey': active_journey,
            'last_ended_journey': last_ended_journey,
            'current_safe_place': current_safe_place_info,

            # Phase 6: Add location sharing paused status for parent dashboard
            'location_sharing_paused': student.location_sharing_paused,
        })

    # Include parent's home location in response
    return Response({
        'success': True,
        'students': students_payload,
        'parent_home_latitude': float(request.user.parent_home_latitude) if request.user.parent_home_latitude else None,
        'parent_home_longitude': float(request.user.parent_home_longitude) if request.user.parent_home_longitude else None,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def parent_update_location(request):
    """
    POST: Update parent's live location
    Only parents can update their location
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can update their location'
        }, status=status.HTTP_403_FORBIDDEN)

    latitude = request.data.get('latitude')
    longitude = request.data.get('longitude')

    if not latitude or not longitude:
        return Response({
            'success': False,
            'message': 'latitude and longitude are required'
        }, status=status.HTTP_400_BAD_REQUEST)

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except ValueError:
        return Response({
            'success': False,
            'message': 'Invalid coordinates format'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Validate coordinate ranges
    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        return Response({
            'success': False,
            'message': 'Coordinates out of valid range'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Update parent's live location
    request.user.parent_current_latitude = latitude
    request.user.parent_current_longitude = longitude
    request.user.parent_last_location_update = timezone.now()
    request.user.is_sharing_live_location = True
    request.user.save()

    return Response({
        'success': True,
        'message': 'Location updated successfully',
        'latitude': latitude,
        'longitude': longitude,
        'updated_at': request.user.parent_last_location_update.isoformat()
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def parent_stop_sharing_location(request):
    """
    POST: Stop sharing parent's live location
    Only parents can stop sharing their location
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can stop sharing their location'
        }, status=status.HTTP_403_FORBIDDEN)

    request.user.is_sharing_live_location = False
    request.user.save()

    return Response({
        'success': True,
        'message': 'Location sharing stopped'
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def parent_get_location(request):
    """
    GET: Retrieve parent's live location status
    Only parents can access their own location status
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can access their location status'
        }, status=status.HTTP_403_FORBIDDEN)

    return Response({
        'success': True,
        'is_sharing_live_location': request.user.is_sharing_live_location,
        'current_latitude': float(request.user.parent_current_latitude) if request.user.parent_current_latitude else None,
        'current_longitude': float(request.user.parent_current_longitude) if request.user.parent_current_longitude else None,
        'last_location_update': request.user.parent_last_location_update.isoformat() if request.user.parent_last_location_update else None,
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def parent_link_student(request):
    """Parent links a student using student ID, email, or invite code."""
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can link students',
        }, status=status.HTTP_403_FORBIDDEN)

    serializer = LinkStudentSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({
            'success': False,
            'errors': serializer.errors,
        }, status=status.HTTP_400_BAD_REQUEST)

    identifier = serializer.validated_data['identifier']
    student = _find_student_by_identifier(identifier)

    if not student:
        return Response({
            'success': False,
            'message': 'No student found with that ID, email, or invite code.',
        }, status=status.HTTP_404_NOT_FOUND)

    if StudentParentLink.objects.filter(parent=request.user, student=student).exists():
        return Response({
            'success': False,
            'message': 'This student is already linked to your account.',
        }, status=status.HTTP_400_BAD_REQUEST)

    link = StudentParentLink.objects.create(parent=request.user, student=student)
    link_data = {
        'link_id': link.id,
        'student_id': student.id,
        'username': student.username,
        'full_name': student.get_full_name() or student.username,
    }

    return Response({
        'success': True,
        'message': f'Successfully linked with {link_data["full_name"]}.',
        'link': link_data,
    }, status=status.HTTP_201_CREATED)


# ==================== ADMIN STATISTICS ====================


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_overview(request):
    if not request.user.is_staff:
        return Response({
            'success': False,
            'message': 'Admin access required',
        }, status=status.HTTP_403_FORBIDDEN)

    return Response({
        'success': True,
        'total_users': CustomUser.objects.count(),
        'total_students': CustomUser.objects.filter(role='STUDENT').count(),
        'total_parents': CustomUser.objects.filter(role='PARENT').count(),
        'active_travel_sessions': TravelSession.objects.filter(status='ACTIVE').count(),
        'sos_alerts': SOSAlert.objects.count(),
        'active_sos_alerts': SOSAlert.objects.filter(is_active=True).count(),
        'student_parent_links': StudentParentLink.objects.count(),
    })


# ==================== SAFE PLACE MANAGEMENT APIs ====================

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def safe_place_create(request):
    """
    POST: Create a new safe place for a linked student
    Only parents can create safe places for linked students
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can create safe places'
        }, status=status.HTTP_403_FORBIDDEN)

    serializer = SafePlaceCreateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({
            'success': False,
            'errors': serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

    student_data = serializer.validated_data.get('student')

    # Handle both ID and CustomUser object from serializer
    if isinstance(student_data, CustomUser):
        student = student_data
    else:
        # Verify student exists
        try:
            student = CustomUser.objects.get(id=student_data, role='STUDENT')
        except CustomUser.DoesNotExist:
            return Response({
                'success': False,
                'message': 'Student not found'
            }, status=status.HTTP_404_NOT_FOUND)

    # Verify parent is linked to student
    if not StudentParentLink.objects.filter(
        parent=request.user,
        student=student
    ).exists():
        return Response({
            'success': False,
            'message': 'You are not linked to this student'
        }, status=status.HTTP_403_FORBIDDEN)

    # Phase 2: Geocoding implementation
    address = serializer.validated_data.get('address')
    name = serializer.validated_data.get('name')
    radius_meters = serializer.validated_data.get('radius_meters', 100)

    try:
        geocoded = forward_geocode(address, user_id=request.user.id)
    except GeocodingRateLimitError:
        return Response({
            'success': False,
            'message': 'Geocoding rate limit exceeded. Please wait before trying again.'
        }, status=status.HTTP_429_TOO_MANY_REQUESTS)
    except GeocodingNotFoundError:
        return Response({
            'success': False,
            'message': f'Address not found: {address}. Please check the address and try again.'
        }, status=status.HTTP_400_BAD_REQUEST)
    except GeocodingError as e:
        return Response({
            'success': False,
            'message': f'Geocoding failed: {str(e)}'
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    # Create safe place with geocoded coordinates
    safe_place = SafePlace.objects.create(
        student=student,
        created_by=request.user,
        name=name,
        address=address,
        latitude=geocoded['latitude'],
        longitude=geocoded['longitude'],
        radius_meters=radius_meters,
        geocoding_provider=geocoded['provider'],
        geocoding_request_id=None,  # Nominatim doesn't provide request IDs
    )

    response_serializer = SafePlaceSerializer(safe_place)
    return Response({
        'success': True,
        'message': 'Safe place created successfully',
        'data': response_serializer.data
    }, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def safe_place_list(request):
    """
    GET: List safe places
    Parents: list places for linked students (filtered by student_id query param)
    Students: list only their own places
    """
    student_id = request.query_params.get('student_id')

    if request.user.role == 'STUDENT':
        # Students can only view their own places
        if student_id and int(student_id) != request.user.id:
            return Response({
                'success': False,
                'message': 'Students can only view their own safe places'
            }, status=status.HTTP_403_FORBIDDEN)
        places = SafePlace.objects.filter(student=request.user, is_active=True)
    elif request.user.role == 'PARENT':
        # Parents can view places for linked students
        if student_id:
            # Verify parent is linked to this student
            if not StudentParentLink.objects.filter(
                parent=request.user,
                student_id=student_id
            ).exists():
                return Response({
                    'success': False,
                    'message': 'You are not linked to this student'
                }, status=status.HTTP_403_FORBIDDEN)
            places = SafePlace.objects.filter(student_id=student_id, is_active=True)
        else:
            # List places for all linked students
            student_ids = StudentParentLink.objects.filter(
                parent=request.user
            ).values_list('student_id', flat=True)
            places = SafePlace.objects.filter(student_id__in=student_ids, is_active=True)
    else:
        return Response({
            'success': False,
            'message': 'Access denied'
        }, status=status.HTTP_403_FORBIDDEN)

    serializer = SafePlaceSerializer(places, many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def safe_place_update(request, place_id):
    """
    PUT/PATCH: Update a safe place
    Only parents can update safe places for linked students
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can update safe places'
        }, status=status.HTTP_403_FORBIDDEN)

    try:
        place = SafePlace.objects.get(id=place_id)
    except SafePlace.DoesNotExist:
        return Response({
            'success': False,
            'message': 'Safe place not found'
        }, status=status.HTTP_404_NOT_FOUND)

    # Verify parent is linked to the student
    if not StudentParentLink.objects.filter(
        parent=request.user,
        student=place.student
    ).exists():
        return Response({
            'success': False,
            'message': 'You are not linked to this student'
        }, status=status.HTTP_403_FORBIDDEN)

    # Phase 2: Geocoding implementation for address updates
    # If address is being updated, geocode it
    new_address = request.data.get('address')
    if new_address:
        try:
            geocoded = forward_geocode(new_address, user_id=request.user.id)
            # Update the place instance directly with geocoded coordinates
            place.latitude = geocoded['latitude']
            place.longitude = geocoded['longitude']
            place.geocoding_provider = geocoded['provider']
            place.geocoding_request_id = None
            place.save(update_fields=['latitude', 'longitude', 'geocoding_provider', 'geocoding_request_id'])
        except GeocodingRateLimitError:
            return Response({
                'success': False,
                'message': 'Geocoding rate limit exceeded. Please wait before trying again.'
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except GeocodingNotFoundError:
            return Response({
                'success': False,
                'message': f'Address not found: {new_address}. Please check the address and try again.'
            }, status=status.HTTP_400_BAD_REQUEST)
        except GeocodingError as e:
            return Response({
                'success': False,
                'message': f'Geocoding failed: {str(e)}'
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    # Use partial=True for both PUT and PATCH to allow partial updates
    serializer = SafePlaceUpdateSerializer(
        place,
        data=request.data,
        partial=True
    )

    if not serializer.is_valid():
        return Response({
            'success': False,
            'errors': serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

    serializer.save()
    response_serializer = SafePlaceSerializer(place)
    return Response({
        'success': True,
        'message': 'Safe place updated successfully',
        'data': response_serializer.data
    }, status=status.HTTP_200_OK)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def safe_place_delete(request, place_id):
    """
    DELETE: Delete a safe place
    Only parents can delete safe places for linked students
    """
    if request.user.role != 'PARENT':
        return Response({
            'success': False,
            'message': 'Only parents can delete safe places'
        }, status=status.HTTP_403_FORBIDDEN)

    try:
        place = SafePlace.objects.get(id=place_id)
    except SafePlace.DoesNotExist:
        return Response({
            'success': False,
            'message': 'Safe place not found'
        }, status=status.HTTP_404_NOT_FOUND)

    # Verify parent is linked to the student
    if not StudentParentLink.objects.filter(
        parent=request.user,
        student=place.student
    ).exists():
        return Response({
            'success': False,
            'message': 'You are not linked to this student'
        }, status=status.HTTP_403_FORBIDDEN)

    place.delete()
    return Response({
        'success': True,
        'message': 'Safe place deleted successfully'
    }, status=status.HTTP_200_OK)

