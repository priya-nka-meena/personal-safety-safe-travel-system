from django.test import TestCase
from django.utils import timezone
from datetime import datetime, timedelta
from django.contrib.auth import get_user_model
from core.models import SafePlace, StudentParentLink
from tracking.models import StudentZoneState, ZoneTransitionEvent, StudentLatestLocation, TravelSession
from tracking.utils import detect_zone_state, haversine_distance
import uuid

CustomUser = get_user_model()


class ZoneDetectionTests(TestCase):
    """Tests for zone detection logic with confirmation"""
    
    def setUp(self):
        """Set up test fixtures"""
        # Create student and parent
        self.student = CustomUser.objects.create_user(
            username='teststudent',
            email='student@test.com',
            password='testpass123',
            role='STUDENT',
            auto_journey_enabled=True,
            location_sharing_paused=False
        )
        
        self.parent = CustomUser.objects.create_user(
            username='testparent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        
        # Link parent to student
        StudentParentLink.objects.create(student=self.student, parent=self.parent)
        
        # Create safe place (home) near coordinates
        self.home_place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street, New Delhi',
            latitude=28.6139,
            longitude=77.2090,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )
        
        # Create another safe place (college)
        self.college_place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='college',
            address='Test College, New Delhi',
            latitude=28.6200,
            longitude=77.2200,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )
    
    def test_detect_zone_inside_entry_threshold(self):
        """Test detection when student is inside entry threshold"""
        # Location 50m from home (inside entry threshold of 100m)
        latitude = 28.6139 + (0.0005)  # ~50m north
        longitude = 77.2090
        server_time = timezone.now()
        
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        # First update should set candidate, not confirm yet
        self.assertIsNotNone(result)
        self.assertEqual(result['status'], 'UNKNOWN')  # Still unknown until confirmed
        
        # Second update should confirm entry
        result2 = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=20),
            server_time=server_time + timedelta(seconds=20)
        )
        
        self.assertEqual(result2['status'], 'INSIDE')
        self.assertEqual(result2['safe_place_name'], 'home')
    
    def test_detect_zone_outside_exit_threshold(self):
        """Test detection when student is outside exit threshold"""
        # Location 200m from home (outside exit threshold of 150m)
        latitude = 28.6139 + (0.002)  # ~200m north
        longitude = 77.2090
        server_time = timezone.now()
        
        # First enter the zone
        detect_zone_state(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        # Confirm entry with second update
        detect_zone_state(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=20),
            server_time=server_time + timedelta(seconds=20)
        )
        
        # Now move outside
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=40),
            server_time=server_time + timedelta(seconds=40)
        )
        
        # Should set candidate to OUTSIDE
        zone_state = StudentZoneState.objects.get(student=self.student)
        self.assertEqual(zone_state.candidate_status, 'OUTSIDE')
        
        # Confirm exit with second update
        result2 = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=60),
            server_time=server_time + timedelta(seconds=60)
        )
        
        self.assertEqual(result2['status'], 'OUTSIDE')
        self.assertIsNone(result2['safe_place_name'])
    
    def test_hysteresis_maintains_state(self):
        """Test that hysteresis zone maintains previous state"""
        # Location 125m from home (between 100m entry and 150m exit)
        latitude = 28.6139 + (0.00125)  # ~125m north
        longitude = 77.2090
        server_time = timezone.now()
        
        # First enter the zone
        detect_zone_state(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        detect_zone_state(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=20),
            server_time=server_time + timedelta(seconds=20)
        )
        
        # Now move to hysteresis zone
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=40),
            server_time=server_time + timedelta(seconds=40)
        )
        
        # Should maintain INSIDE state
        self.assertEqual(result['status'], 'INSIDE')
        self.assertEqual(result['safe_place_name'], 'home')
    
    def test_confirmation_required_for_transition(self):
        """Test that multiple confirmations are required for transition"""
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        # First update - candidate set
        result1 = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        zone_state = StudentZoneState.objects.get(student=self.student)
        self.assertEqual(zone_state.confirmation_count, 1)
        self.assertEqual(zone_state.zone_status, 'UNKNOWN')
        
        # Second update - should confirm (CONFIRMATION_REQUIRED = 2)
        result2 = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=20),
            server_time=server_time + timedelta(seconds=20)
        )
        
        zone_state.refresh_from_db()
        self.assertEqual(zone_state.zone_status, 'INSIDE')
        self.assertEqual(zone_state.confirmation_count, 0)  # Reset after confirmation
    
    def test_candidate_reset_on_gap(self):
        """Test that candidates are reset after time gap"""
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        # Set candidate
        detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        zone_state = StudentZoneState.objects.get(student=self.student)
        self.assertEqual(zone_state.confirmation_count, 1)
        
        # Wait longer than CONFIRMATION_TIMEOUT (300 seconds)
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=350),
            server_time=server_time + timedelta(seconds=350)
        )
        
        zone_state.refresh_from_db()
        # Candidate should be reset
        self.assertEqual(zone_state.confirmation_count, 1)  # Reset and started fresh
    
    def test_auto_journey_disabled_skips_detection(self):
        """Test that zone detection is skipped when auto_journey_enabled is False"""
        self.student.auto_journey_enabled = False
        self.student.save()
        
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        # Should return None (detection skipped)
        self.assertIsNone(result)
        
        # But location should still be stored
        latest_location = StudentLatestLocation.objects.get(student=self.student)
        self.assertEqual(float(latest_location.latitude), latitude)
    
    def test_no_safe_places_returns_outside(self):
        """Test that student with no safe places returns OUTSIDE"""
        # Delete all safe places
        SafePlace.objects.filter(student=self.student).delete()
        
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        self.assertEqual(result['status'], 'OUTSIDE')
        self.assertIsNone(result['safe_place_name'])
    
    def test_inactive_safe_places_ignored(self):
        """Test that inactive safe places are ignored"""
        # Deactivate all safe places
        self.home_place.is_active = False
        self.home_place.save()
        self.college_place.is_active = False
        self.college_place.save()
        
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        result = detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        # Should be OUTSIDE since all safe places are inactive
        self.assertEqual(result['status'], 'OUTSIDE')
    
    def test_transition_event_created(self):
        """Test that ZoneTransitionEvent is created on confirmed transition"""
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        # Confirm entry
        detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time + timedelta(seconds=20),
            server_time=server_time + timedelta(seconds=20)
        )
        
        # Check that transition event was created
        transitions = ZoneTransitionEvent.objects.filter(student=self.student)
        self.assertEqual(transitions.count(), 1)
        self.assertEqual(transitions.first().transition_type, 'ENTRY')
        self.assertEqual(transitions.first().safe_place_name_snapshot, 'home')
    
    def test_student_zone_state_singleton(self):
        """Test that only one StudentZoneState exists per student"""
        latitude = 28.6139
        longitude = 77.2090
        server_time = timezone.now()
        
        detect_zone_state(
            student=self.student,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=10,
            capture_time=server_time,
            server_time=server_time
        )
        
        # Should only have one zone state
        zone_states = StudentZoneState.objects.filter(student=self.student)
        self.assertEqual(zone_states.count(), 1)


class StudentLocationUpdateEndpointTests(TestCase):
    """Tests for the student location update endpoint"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.student = CustomUser.objects.create_user(
            username='teststudent',
            email='student@test.com',
            password='testpass123',
            role='STUDENT',
            auto_journey_enabled=True,
            location_sharing_paused=False
        )
        
        self.parent = CustomUser.objects.create_user(
            username='testparent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        
        StudentParentLink.objects.create(student=self.student, parent=self.parent)
        
        self.home_place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )
        
        # Login the student
        self.client.login(username='teststudent', password='testpass123')
    
    def test_student_location_update_success(self):
        """Test successful location update"""
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'accuracy_meters': 10
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertIn('location', data)
        self.assertIn('zone_state', data)
    
    def test_student_location_update_requires_auth(self):
        """Test that authentication is required"""
        self.client.logout()
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 403)  # Forbidden (DRF returns 403 for unauthenticated with IsAuthenticated)
    
    def test_student_location_update_student_only(self):
        """Test that only students can use the endpoint"""
        self.client.logout()
        self.client.login(username='testparent', password='testpass123')
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 403)  # Forbidden
        data = response.json()
        self.assertIn('Only students can update location', data['message'])
    
    def test_student_location_update_required_fields(self):
        """Test that latitude and longitude are required"""
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn('latitude and longitude are required', data['message'])
    
    def test_student_location_update_invalid_coordinates(self):
        """Test validation of coordinate ranges"""
        response = self.client.post('/api/student/location/update/', {
            'latitude': 95,  # Invalid latitude
            'longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn('Coordinates out of valid range', data['message'])
    
    def test_student_location_update_with_capture_time(self):
        """Test location update with capture time"""
        capture_time = timezone.now()
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'accuracy_meters': 10,
            'capture_time': capture_time.isoformat()
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
    
    def test_student_location_update_future_timestamp_rejected(self):
        """Test that future timestamps are rejected"""
        future_time = timezone.now() + timedelta(minutes=5)
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'capture_time': future_time.isoformat()
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn('Capture time is in the future', data['message'])
    
    def test_student_location_update_stale_timestamp_rejected(self):
        """Test that stale timestamps are rejected"""
        stale_time = timezone.now() - timedelta(minutes=10)
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'capture_time': stale_time.isoformat()
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertIn('stale', data['message'].lower())


class PrivacySettingsTests(TestCase):
    """Tests for privacy setting enforcement"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.student = CustomUser.objects.create_user(
            username='teststudent',
            email='student@test.com',
            password='testpass123',
            role='STUDENT',
            auto_journey_enabled=True,
            location_sharing_paused=False
        )
        
        self.parent = CustomUser.objects.create_user(
            username='testparent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        
        StudentParentLink.objects.create(student=self.student, parent=self.parent)
        
        self.home_place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )
        
        self.client.login(username='teststudent', password='testpass123')
    
    def test_location_sharing_paused_blocks_updates(self):
        """Test that paused location sharing blocks updates"""
        self.student.location_sharing_paused = True
        self.student.save()
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data['code'], 'LOCATION_SHARING_PAUSED')
        
        # Verify location was not stored
        with self.assertRaises(StudentLatestLocation.DoesNotExist):
            StudentLatestLocation.objects.get(student=self.student)
    
    def test_auto_journey_disabled_skips_zone_detection(self):
        """Test that disabled auto journey skips zone detection"""
        self.student.auto_journey_enabled = False
        self.student.save()
        
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data['zone_state'])
        self.assertIn('zone detection disabled', data['message'])
        
        # But location should still be stored
        latest_location = StudentLatestLocation.objects.get(student=self.student)
        self.assertIsNotNone(latest_location)
    
    def test_poor_accuracy_skips_zone_detection(self):
        """Test that poor GPS accuracy skips zone detection"""
        response = self.client.post('/api/student/location/update/', {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'accuracy_meters': 100  # > GPS_ACCURACY_THRESHOLD_METERS (50)
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data['zone_state'])
        self.assertIn('accuracy too poor', data['message'])
        
        # Location should still be stored
        latest_location = StudentLatestLocation.objects.get(student=self.student)
        self.assertIsNotNone(latest_location)


class ManualTrackingCompatibilityTests(TestCase):
    """Tests that manual tracking still works after Phase 3 changes"""
    
    def setUp(self):
        """Set up test fixtures"""
        self.student = CustomUser.objects.create_user(
            username='teststudent',
            email='student@test.com',
            password='testpass123',
            role='STUDENT'
        )
        
        self.parent = CustomUser.objects.create_user(
            username='testparent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        
        StudentParentLink.objects.create(student=self.student, parent=self.parent)
        self.client.login(username='teststudent', password='testpass123')
    
    def test_manual_travel_start_still_works(self):
        """Test that manual travel session start still works"""
        response = self.client.post('/api/travel/start/', {
            'start_latitude': 28.6139,
            'start_longitude': 77.2090
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn('session_id', data)
    
    def test_manual_location_update_still_works(self):
        """Test that manual location update still works"""
        # Create a travel session first
        session = TravelSession.objects.create(
            student=self.student,
            parent=self.parent,
            start_latitude=28.6139,
            start_longitude=77.2090,
            status='ACTIVE'
        )
        
        response = self.client.post('/api/location/update/', {
            'latitude': 28.6140,
            'longitude': 77.2091
        }, content_type='application/json')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
    
    def test_manual_travel_end_still_works(self):
        """Test that manual travel session end still works"""
        session = TravelSession.objects.create(
            student=self.student,
            parent=self.parent,
            start_latitude=28.6139,
            start_longitude=77.2090,
            status='ACTIVE'
        )
        
        response = self.client.post(f'/api/tracking/sessions/{session.id}/end/', content_type='application/json')
        
        self.assertEqual(response.status_code, 200)


class HaversineDistanceTests(TestCase):
    """Tests for the Haversine distance utility"""
    
    def test_haversine_distance_same_point(self):
        """Test distance between same point is zero"""
        distance = haversine_distance(28.6139, 77.2090, 28.6139, 77.2090)
        self.assertAlmostEqual(distance, 0, places=6)
    
    def test_haversine_distance_known_values(self):
        """Test Haversine with known distance values"""
        # Distance from New Delhi to Mumbai is approximately 1150 km
        delhi_lat, delhi_lon = 28.6139, 77.2090
        mumbai_lat, mumbai_lon = 19.0760, 72.8777
        
        distance = haversine_distance(delhi_lat, delhi_lon, mumbai_lat, mumbai_lon)
        
        # Should be approximately 1150 km (within 5% tolerance)
        self.assertGreater(distance, 1100)
        self.assertLess(distance, 1200)
    
    def test_haversine_distance_returns_kilometers(self):
        """Test that distance is returned in kilometers"""
        # 1 degree of latitude is approximately 111 km
        distance = haversine_distance(0, 0, 1, 0)
        self.assertGreater(distance, 100)
        self.assertLess(distance, 120)
