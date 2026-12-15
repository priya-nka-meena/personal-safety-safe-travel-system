from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from core.models import CustomUser, SafePlace, StudentParentLink
from core.serializers import SafePlaceSerializer, SafePlaceCreateSerializer, SafePlaceUpdateSerializer
from core.geocoding import forward_geocode, GeocodingError, GeocodingRateLimitError, GeocodingNotFoundError
from unittest.mock import patch, MagicMock
import uuid

User = get_user_model()


class SafePlaceModelTests(TestCase):
    """Tests for SafePlace model constraints and behavior"""

    def setUp(self):
        """Create test users"""
        self.student = User.objects.create_user(
            username='test_student',
            email='student@test.com',
            password='testpass123',
            role='STUDENT'
        )
        self.parent = User.objects.create_user(
            username='test_parent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        # Link parent to student
        StudentParentLink.objects.create(
            student=self.student,
            parent=self.parent
        )

    def test_safe_place_creation(self):
        """Test creating a safe place with valid data"""
        place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )
        self.assertEqual(place.name, 'home')
        self.assertEqual(place.student, self.student)
        self.assertEqual(place.created_by, self.parent)
        self.assertTrue(place.is_active)

    def test_name_normalization_lowercase(self):
        """Test that names are normalized to lowercase"""
        place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='HOME',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )
        self.assertEqual(place.name, 'home')

    def test_name_normalization_whitespace(self):
        """Test that names are trimmed of whitespace"""
        place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='  home  ',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )
        self.assertEqual(place.name, 'home')

    def test_unique_name_per_student(self):
        """Test that duplicate names for the same student are prevented"""
        SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )

        # Attempt to create duplicate
        with self.assertRaises(Exception):  # Will raise IntegrityError
            SafePlace.objects.create(
                student=self.student,
                created_by=self.parent,
                name='HOME',  # Different case but same after normalization
                address='456 Test Street',
                latitude=28.6140,
                longitude=77.2091
            )

    def test_different_students_can_have_same_name(self):
        """Test that different students can have places with the same name"""
        other_student = User.objects.create_user(
            username='other_student',
            email='other@test.com',
            password='testpass123',
            role='STUDENT'
        )

        place1 = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )

        place2 = SafePlace.objects.create(
            student=other_student,
            created_by=self.parent,
            name='home',
            address='456 Test Street',
            latitude=28.6140,
            longitude=77.2091
        )

        self.assertEqual(place1.name, place2.name)
        self.assertNotEqual(place1.student, place2.student)

    def test_uuid_primary_key(self):
        """Test that SafePlace uses UUID primary key"""
        place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )
        self.assertIsInstance(place.id, uuid.UUID)

    def test_default_threshold_values(self):
        """Test that threshold fields have correct defaults"""
        place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )
        self.assertEqual(place.radius_meters, 100)
        self.assertEqual(place.entry_threshold_meters, 100)
        self.assertEqual(place.exit_threshold_meters, 150)


class CustomUserExtensionsTests(TestCase):
    """Tests for CustomUser extensions"""

    def test_location_sharing_paused_default(self):
        """Test that location_sharing_paused defaults to False"""
        user = User.objects.create_user(
            username='test_user',
            email='test@test.com',
            password='testpass123'
        )
        self.assertFalse(user.location_sharing_paused)

    def test_auto_journey_enabled_default(self):
        """Test that auto_journey_enabled defaults to False"""
        user = User.objects.create_user(
            username='test_user',
            email='test@test.com',
            password='testpass123'
        )
        self.assertFalse(user.auto_journey_enabled)


class SafePlaceSerializerTests(TestCase):
    """Tests for SafePlace serializers"""

    def setUp(self):
        """Create test users and safe place"""
        self.student = User.objects.create_user(
            username='test_student',
            email='student@test.com',
            password='testpass123',
            role='STUDENT'
        )
        self.parent = User.objects.create_user(
            username='test_parent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        StudentParentLink.objects.create(
            student=self.student,
            parent=self.parent
        )
        self.place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )

    def test_safe_place_serializer(self):
        """Test SafePlaceSerializer serialization"""
        serializer = SafePlaceSerializer(self.place)
        data = serializer.data
        self.assertEqual(data['name'], 'home')
        self.assertEqual(data['address'], '123 Test Street')
        self.assertIn('student_username', data)
        self.assertIn('created_by_username', data)

    def test_safe_place_create_serializer_name_normalization(self):
        """Test that SafePlaceCreateSerializer normalizes names"""
        serializer = SafePlaceCreateSerializer(data={
            'student': self.student.id,
            'name': '  COLLEGE  ',
            'address': '456 Test Street',
            'radius_meters': 150
        })
        if not serializer.is_valid():
            print("Validation errors:", serializer.errors)
        self.assertTrue(serializer.is_valid(), f"Serializer validation failed with errors: {serializer.errors}")
        self.assertEqual(serializer.validated_data['name'], 'college')

    def test_safe_place_update_serializer_name_normalization(self):
        """Test that SafePlaceUpdateSerializer normalizes names"""
        serializer = SafePlaceUpdateSerializer(
            self.place,
            data={'name': '  COLLEGE  '},
            partial=True
        )
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['name'], 'college')


class SafePlaceAPITests(TestCase):
    """Tests for SafePlace CRUD API endpoints"""

    def setUp(self):
        """Create test users and link them"""
        self.student = User.objects.create_user(
            username='test_student',
            email='student@test.com',
            password='testpass123',
            role='STUDENT'
        )
        self.parent = User.objects.create_user(
            username='test_parent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        self.other_parent = User.objects.create_user(
            username='other_parent',
            email='other_parent@test.com',
            password='testpass123',
            role='PARENT'
        )
        StudentParentLink.objects.create(
            student=self.student,
            parent=self.parent
        )
        # Create a test safe place with mock coordinates
        self.place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090
        )

    def test_safe_place_list_parent_all_linked_students(self):
        """Test parent can list safe places for all linked students"""
        from django.test import Client
        from django.contrib.auth import authenticate

        client = Client()
        # Login as parent
        client.login(username='test_parent', password='testpass123')

        response = client.get('/api/safe-places/list/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['name'], 'home')

    def test_safe_place_list_parent_specific_student(self):
        """Test parent can list safe places for a specific linked student"""
        from django.test import Client

        client = Client()
        client.login(username='test_parent', password='testpass123')

        response = client.get(f'/api/safe-places/list/?student_id={self.student.id}')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)

    def test_safe_place_list_parent_unlinked_student_denied(self):
        """Test parent cannot list safe places for unlinked student"""
        from django.test import Client

        other_student = User.objects.create_user(
            username='other_student',
            email='other@test.com',
            password='testpass123',
            role='STUDENT'
        )

        client = Client()
        client.login(username='test_parent', password='testpass123')

        response = client.get(f'/api/safe-places/list/?student_id={other_student.id}')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_list_student_own_places(self):
        """Test student can list only their own safe places"""
        from django.test import Client

        client = Client()
        client.login(username='test_student', password='testpass123')

        response = client.get('/api/safe-places/list/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['name'], 'home')

    def test_safe_place_list_student_other_student_denied(self):
        """Test student cannot list other student's safe places"""
        from django.test import Client

        other_student = User.objects.create_user(
            username='other_student',
            email='other@test.com',
            password='testpass123',
            role='STUDENT'
        )

        client = Client()
        client.login(username='test_student', password='testpass123')

        response = client.get(f'/api/safe-places/list/?student_id={other_student.id}')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_create_requires_parent(self):
        """Test only parents can create safe places"""
        from django.test import Client

        client = Client()
        client.login(username='test_student', password='testpass123')

        response = client.post('/api/safe-places/', {
            'student': self.student.id,
            'name': 'college',
            'address': '456 Test Street'
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_create_geocoding_not_implemented(self):
        """Test safe place creation with geocoding in Phase 2"""
        from django.test import Client
        from unittest.mock import patch

        client = Client()
        client.login(username='test_parent', password='testpass123')

        # Mock the geocoding service
        with patch('core.views.forward_geocode') as mock_geocode:
            mock_geocode.return_value = {
                'latitude': 28.6139,
                'longitude': 77.2090,
                'display_name': '456 Test Street, New Delhi',
                'provider': 'nominatim'
            }

            response = client.post('/api/safe-places/', {
                'student': self.student.id,
                'name': 'college',
                'address': '456 Test Street',
                'radius_meters': 150
            }, content_type='application/json')
            self.assertEqual(response.status_code, 201)
            data = response.json()
            self.assertTrue(data['success'])
            self.assertIn('data', data)
            self.assertEqual(data['data']['latitude'], '28.613900')
            self.assertEqual(data['data']['longitude'], '77.209000')

    def test_safe_place_update_requires_parent(self):
        """Test only parents can update safe places"""
        from django.test import Client

        client = Client()
        client.login(username='test_student', password='testpass123')

        response = client.put(f'/api/safe-places/{self.place.id}/update/', {
            'radius_meters': 200
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_update_unlinked_parent_denied(self):
        """Test unlinked parent cannot update safe place"""
        from django.test import Client

        client = Client()
        client.login(username='other_parent', password='testpass123')

        response = client.put(f'/api/safe-places/{self.place.id}/update/', {
            'radius_meters': 200
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_update_address_blocked_phase1(self):
        """Test address updates with geocoding in Phase 2"""
        from django.test import Client
        from unittest.mock import patch
        from django.core.cache import cache

        cache.clear()  # Clear cache for test isolation

        client = Client()
        client.login(username='test_parent', password='testpass123')

        # Mock the geocoding service
        with patch('core.views.forward_geocode') as mock_geocode:
            mock_geocode.return_value = {
                'latitude': 28.6500,
                'longitude': 77.2200,
                'display_name': '789 Test Street, New Delhi',
                'provider': 'nominatim'
            }

            response = client.patch(f'/api/safe-places/{self.place.id}/update/', {
                'address': '789 Test Street'
            }, content_type='application/json')
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertTrue(data['success'])
            self.assertEqual(data['data']['latitude'], '28.650000')
            self.assertEqual(data['data']['longitude'], '77.220000')

    def test_safe_place_update_radius_allowed(self):
        """Test non-address updates are allowed"""
        from django.test import Client

        client = Client()
        client.login(username='test_parent', password='testpass123')

        response = client.patch(f'/api/safe-places/{self.place.id}/update/', {
            'radius_meters': 200
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['data']['radius_meters'], 200)

    def test_safe_place_create_geocoding_not_found(self):
        """Test safe place creation when address not found"""
        from django.test import Client
        from unittest.mock import patch
        from core.geocoding import GeocodingNotFoundError

        client = Client()
        client.login(username='test_parent', password='testpass123')

        with patch('core.views.forward_geocode') as mock_geocode:
            mock_geocode.side_effect = GeocodingNotFoundError("Address not found")

            response = client.post('/api/safe-places/', {
                'student': self.student.id,
                'name': 'college',
                'address': 'Invalid Address That Does Not Exist',
                'radius_meters': 150
            }, content_type='application/json')
            self.assertEqual(response.status_code, 400)
            data = response.json()
            self.assertFalse(data['success'])
            self.assertIn('not found', data['message'].lower())

    def test_safe_place_create_geocoding_rate_limit(self):
        """Test safe place creation when rate limit exceeded"""
        from django.test import Client
        from unittest.mock import patch
        from core.geocoding import GeocodingRateLimitError

        client = Client()
        client.login(username='test_parent', password='testpass123')

        with patch('core.views.forward_geocode') as mock_geocode:
            mock_geocode.side_effect = GeocodingRateLimitError("Rate limit exceeded")

            response = client.post('/api/safe-places/', {
                'student': self.student.id,
                'name': 'college',
                'address': '456 Test Street',
                'radius_meters': 150
            }, content_type='application/json')
            self.assertEqual(response.status_code, 429)
            data = response.json()
            self.assertFalse(data['success'])
            self.assertIn('rate limit', data['message'].lower())

    def test_safe_place_delete_requires_parent(self):
        """Test only parents can delete safe places"""
        from django.test import Client

        client = Client()
        client.login(username='test_student', password='testpass123')

        response = client.delete(f'/api/safe-places/{self.place.id}/delete/')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_delete_unlinked_parent_denied(self):
        """Test unlinked parent cannot delete safe place"""
        from django.test import Client

        client = Client()
        client.login(username='other_parent', password='testpass123')

        response = client.delete(f'/api/safe-places/{self.place.id}/delete/')
        self.assertEqual(response.status_code, 403)

    def test_safe_place_delete_linked_parent_allowed(self):
        """Test linked parent can delete safe place"""
        from django.test import Client

        client = Client()
        client.login(username='test_parent', password='testpass123')

        response = client.delete(f'/api/safe-places/{self.place.id}/delete/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])


class GeocodingServiceTests(TestCase):
    """Tests for geocoding service with mocked external requests"""

    def setUp(self):
        """Set up test fixtures"""
        from django.core.cache import cache
        cache.clear()  # Clear cache to ensure test isolation

        self.test_address = "Hari Nagar, New Delhi, 110064"
        self.mock_response = {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'display_name': 'Hari Nagar, New Delhi, 110064, India',
            'provider': 'nominatim'
        }

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_success(self, mock_get, mock_cache_get):
        """Test successful forward geocoding"""
        mock_cache_get.return_value = None  # Bypass cache
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = [{
            'lat': '28.6139',
            'lon': '77.2090',
            'display_name': 'Hari Nagar, New Delhi, 110064, India'
        }]
        mock_get.return_value = mock_response

        result = forward_geocode(self.test_address)

        self.assertEqual(result['latitude'], 28.6139)
        self.assertEqual(result['longitude'], 77.2090)
        self.assertEqual(result['provider'], 'nominatim')
        mock_get.assert_called_once()

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_not_found(self, mock_get, mock_cache_get):
        """Test geocoding when address not found"""
        mock_cache_get.return_value = None  # Bypass cache
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = []
        mock_get.return_value = mock_response

        with self.assertRaises(GeocodingNotFoundError):
            forward_geocode("Invalid Address That Does Not Exist")

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_rate_limit(self, mock_get, mock_cache_get):
        """Test geocoding when Nominatim returns 429"""
        mock_cache_get.return_value = None  # Bypass cache
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_get.return_value = mock_response

        with self.assertRaises(GeocodingRateLimitError):
            forward_geocode(self.test_address)

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_timeout(self, mock_get, mock_cache_get):
        """Test geocoding when request times out"""
        import requests
        mock_cache_get.return_value = None  # Bypass cache
        mock_get.side_effect = requests.Timeout()

        with self.assertRaises(GeocodingError):
            forward_geocode(self.test_address)

    @patch('core.geocoding.requests.get')
    def test_forward_geocode_empty_address(self, mock_get):
        """Test geocoding with empty address"""
        with self.assertRaises(GeocodingError):
            forward_geocode("")

        with self.assertRaises(GeocodingError):
            forward_geocode("   ")

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_caching(self, mock_get, mock_cache_get):
        """Test that geocoding results are cached"""
        mock_cache_get.return_value = None  # First call bypasses cache
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = [{
            'lat': '28.6139',
            'lon': '77.2090',
            'display_name': 'Hari Nagar, New Delhi, 110064, India'
        }]
        mock_get.return_value = mock_response

        # First call should make HTTP request
        result1 = forward_geocode(self.test_address)
        self.assertEqual(mock_get.call_count, 1)

        # Second call should use cache - change mock to return cached value
        cached_result = {
            'latitude': 28.6139,
            'longitude': 77.2090,
            'display_name': 'Hari Nagar, New Delhi, 110064, India',
            'provider': 'nominatim'
        }
        mock_cache_get.return_value = cached_result

        result2 = forward_geocode(self.test_address)
        self.assertEqual(mock_get.call_count, 1)  # Still 1, not 2

        self.assertEqual(result1['latitude'], result2['latitude'])

    @patch('core.geocoding.cache.get')
    @patch('core.geocoding.cache.set')
    @patch('core.geocoding.requests.get')
    def test_forward_geocode_rate_limit_enforcement(self, mock_get, mock_cache_set, mock_cache_get):
        """Test that rate limiting is enforced"""
        mock_cache_get.return_value = None  # Bypass cache for geocoding
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = [{
            'lat': '28.6139',
            'lon': '77.2090',
            'display_name': 'Hari Nagar, New Delhi, 110064, India'
        }]
        mock_get.return_value = mock_response

        # Simulate rate limit already reached by mocking cache.get for rate limit
        def mock_cache_get_side_effect(key, default=None):
            if 'rate_limit' in key:
                return 10  # Already at limit
            return None  # Not cached

        mock_cache_get.side_effect = mock_cache_get_side_effect

        with self.assertRaises(GeocodingRateLimitError):
            forward_geocode(self.test_address, user_id=1)


class ParentMonitoringTests(TestCase):
    """Tests for enhanced parent monitoring API (Phase 5)"""

    def setUp(self):
        """Set up test fixtures"""
        self.parent = CustomUser.objects.create_user(
            username='testparent',
            email='parent@test.com',
            password='testpass123',
            role='PARENT',
            parent_home_latitude=28.6139,
            parent_home_longitude=77.2090
        )

        self.student = CustomUser.objects.create_user(
            username='teststudent',
            email='student@test.com',
            password='testpass123',
            role='STUDENT',
            home_latitude=28.6139,
            home_longitude=77.2090,
            auto_journey_enabled=True,
            location_sharing_paused=False
        )

        StudentParentLink.objects.create(student=self.student, parent=self.parent)
        self.client.login(username='testparent', password='testpass123')

    def test_basic_monitoring_backward_compatibility(self):
        """Test that all existing fields are preserved"""
        response = self.client.get('/api/parent/monitoring/')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(len(data['students']), 1)

        student_data = data['students'][0]
        # Existing fields
        self.assertIn('link_id', student_data)
        self.assertIn('student_id', student_data)
        self.assertIn('username', student_data)
        self.assertIn('full_name', student_data)
        self.assertIn('travel_active', student_data)
        self.assertIn('is_online', student_data)
        self.assertIn('session_id', student_data)
        self.assertIn('session_started_at', student_data)
        self.assertIn('latest_location', student_data)
        self.assertIn('home_latitude', student_data)
        self.assertIn('home_longitude', student_data)

        # New fields
        self.assertIn('location_status', student_data)
        self.assertIn('location_status_display', student_data)
        self.assertIn('last_location_update_at', student_data)
        self.assertIn('location_is_stale', student_data)
        self.assertIn('active_journey', student_data)
        self.assertIn('last_ended_journey', student_data)
        self.assertIn('current_safe_place', student_data)

    def test_location_status_at_home(self):
        """Test location status when student is at Home"""
        from tracking.models import StudentZoneState, StudentLatestLocation
        from core.models import SafePlace

        # Create Home safe place
        home = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='Home',
            address='123 Test Street',
            latitude=28.6139,
            longitude=77.2090,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )

        # Create zone state indicating student is inside Home
        zone_state = StudentZoneState.objects.create(
            student=self.student,
            zone_status='INSIDE',
            current_safe_place=home,
            last_latitude=28.6139,
            last_longitude=77.2090,
            last_location_server_time=timezone.now()
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'at_home')
        self.assertEqual(student_data['location_status_display'], 'At Home')
        self.assertEqual(student_data['current_safe_place']['name'], 'home')  # Model normalizes to lowercase

    def test_location_status_at_college(self):
        """Test location status when student is at College"""
        from tracking.models import StudentZoneState, StudentLatestLocation
        from core.models import SafePlace

        # Create College safe place
        college = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='College',
            address='Test College',
            latitude=28.6200,
            longitude=77.2200,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )

        # Create zone state indicating student is inside College
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='INSIDE',
            current_safe_place=college,
            last_latitude=28.6200,
            last_longitude=77.2200,
            last_location_server_time=timezone.now()
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6200,
            longitude=77.2200,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'at_college')
        self.assertEqual(student_data['location_status_display'], 'At College')
        self.assertEqual(student_data['current_safe_place']['name'], 'college')  # Model normalizes to lowercase

    def test_location_status_at_other_safe_place(self):
        """Test location status when student is at a custom-named safe place"""
        from tracking.models import StudentZoneState, StudentLatestLocation
        from core.models import SafePlace

        # Create custom safe place
        library = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='Library',
            address='Test Library',
            latitude=28.6150,
            longitude=77.2150,
            radius_meters=100,
            entry_threshold_meters=100,
            exit_threshold_meters=150,
            is_active=True
        )

        # Create zone state indicating student is inside Library
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='INSIDE',
            current_safe_place=library,
            last_latitude=28.6150,
            last_longitude=77.2150,
            last_location_server_time=timezone.now()
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6150,
            longitude=77.2150,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'at_safe_place')
        self.assertEqual(student_data['location_status_display'], 'At library')  # Model normalizes to lowercase
        self.assertEqual(student_data['current_safe_place']['name'], 'library')  # Model normalizes to lowercase

    def test_location_status_travelling_from_home_to_college(self):
        """Test location status when travelling with named origin/destination"""
        from tracking.models import StudentZoneState, StudentLatestLocation, TravelSession

        # Create zone state indicating student is outside
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='OUTSIDE',
            last_latitude=28.6170,
            last_longitude=77.2170,
            last_location_server_time=timezone.now()
        )

        # Create active automatic session with location names
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='AUTOMATIC',
            start_latitude=28.6139,
            start_longitude=77.2090,
            start_location_name='Home',
            destination_location_name='College'
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'travelling_from_home_to_college')
        self.assertEqual(student_data['location_status_display'], 'Travelling from Home to College')
        self.assertEqual(student_data['active_journey']['creation_mode'], 'AUTOMATIC')
        self.assertEqual(student_data['active_journey']['start_location_name'], 'Home')
        self.assertEqual(student_data['active_journey']['destination_location_name'], 'College')

    def test_location_status_travelling_generic(self):
        """Test location status when travelling without named origin/destination"""
        from tracking.models import StudentZoneState, StudentLatestLocation, TravelSession

        # Create zone state indicating student is outside
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='OUTSIDE',
            last_latitude=28.6170,
            last_longitude=77.2170,
            last_location_server_time=timezone.now()
        )

        # Create active session without location names
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='MANUAL',
            start_latitude=28.6139,
            start_longitude=77.2090
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'travelling')
        self.assertEqual(student_data['location_status_display'], 'Travelling')
        self.assertEqual(student_data['active_journey']['creation_mode'], 'MANUAL')

    def test_location_status_outside_safe_places(self):
        """Test location status when outside safe places with no active session"""
        from tracking.models import StudentZoneState, StudentLatestLocation

        # Create zone state indicating student is outside
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='OUTSIDE',
            last_latitude=28.6170,
            last_longitude=77.2170,
            last_location_server_time=timezone.now()
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'outside_safe_places')
        self.assertEqual(student_data['location_status_display'], 'Outside Safe Places')
        self.assertIsNone(student_data['active_journey'])

    def test_location_status_unknown_zone_state_missing(self):
        """Test location status when zone state is missing"""
        from tracking.models import StudentLatestLocation

        # Create latest location but no zone state
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'unknown')
        self.assertEqual(student_data['location_status_display'], 'Unknown')

    def test_location_status_unknown_zone_state_stale(self):
        """Test location status when zone state is stale"""
        from tracking.models import StudentZoneState, StudentLatestLocation

        # Create stale zone state (older than 5 minutes)
        stale_time = timezone.now() - timedelta(minutes=10)
        StudentZoneState.objects.create(
            student=self.student,
            zone_status='INSIDE',
            last_latitude=28.6139,
            last_longitude=77.2090,
            last_location_server_time=stale_time
        )

        # Create fresh latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'unknown')
        self.assertEqual(student_data['location_status_display'], 'Unknown')
        self.assertTrue(student_data['location_is_stale'])

    def test_location_unavailable_no_location_record(self):
        """Test location unavailable when no location record exists"""
        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'location_unavailable')
        self.assertEqual(student_data['location_status_display'], 'Location Unavailable')
        self.assertIsNone(student_data['latest_location'])

    def test_location_unavailable_privacy_paused(self):
        """Test location unavailable when privacy is paused"""
        from tracking.models import StudentLatestLocation

        self.student.location_sharing_paused = True
        self.student.save()

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['location_status'], 'location_unavailable')
        self.assertEqual(student_data['location_status_display'], 'Location Unavailable')
        self.assertIsNone(student_data['latest_location'])

    def test_stale_location_with_sharing_active(self):
        """Test stale location is preserved when sharing is active"""
        from tracking.models import StudentLatestLocation

        # Create latest location normally
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        # Update server_time to be stale using queryset update (auto_now=True overrides direct set)
        stale_time = timezone.now() - timedelta(minutes=10)
        StudentLatestLocation.objects.filter(student=self.student).update(server_time=stale_time)

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertTrue(student_data['location_is_stale'])
        self.assertFalse(student_data['is_online'])
        self.assertIsNotNone(student_data['latest_location'])
        self.assertEqual(student_data['latest_location']['latitude'], 28.6170)

    def test_stale_location_with_sharing_paused(self):
        """Test stale location is hidden when sharing is paused"""
        from tracking.models import StudentLatestLocation

        self.student.location_sharing_paused = True
        self.student.save()

        # Create latest location normally
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        # Update server_time to be stale using queryset update (auto_now=True overrides direct set)
        stale_time = timezone.now() - timedelta(minutes=10)
        StudentLatestLocation.objects.filter(student=self.student).update(server_time=stale_time)

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertTrue(student_data['location_is_stale'])
        self.assertIsNone(student_data['latest_location'])

    def test_manual_tracking_location_fallback(self):
        """Test manual session location fallback when StudentLatestLocation is missing"""
        from tracking.models import TravelSession

        # Create active manual session with location
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='MANUAL',
            start_latitude=28.6139,
            start_longitude=77.2090,
            current_latitude=28.6170,
            current_longitude=77.2170
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertIsNotNone(student_data['latest_location'])
        self.assertEqual(student_data['latest_location']['latitude'], 28.6170)
        self.assertEqual(student_data['latest_location']['longitude'], 77.2170)

    def test_active_automatic_journey_info(self):
        """Test active automatic journey information"""
        from tracking.models import TravelSession, StudentLatestLocation

        # Create active automatic session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='AUTOMATIC',
            start_latitude=28.6139,
            start_longitude=77.2090,
            start_location_name='Home',
            destination_location_name='College'
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['active_journey']['creation_mode'], 'AUTOMATIC')
        self.assertEqual(student_data['active_journey']['start_location_name'], 'Home')
        self.assertEqual(student_data['active_journey']['destination_location_name'], 'College')
        self.assertNotIn('ended_reason', student_data['active_journey'])

    def test_active_manual_journey_info(self):
        """Test active manual journey information"""
        from tracking.models import TravelSession, StudentLatestLocation

        # Create active manual session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='MANUAL',
            start_latitude=28.6139,
            start_longitude=77.2090
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertEqual(student_data['active_journey']['creation_mode'], 'MANUAL')

    def test_recently_ended_journey_info(self):
        """Test recently ended journey information"""
        from tracking.models import TravelSession, StudentLatestLocation

        # Create ended session within 24 hours
        ended_time = timezone.now() - timedelta(hours=1)
        session = TravelSession.objects.create(
            student=self.student,
            status='ENDED',
            creation_mode='AUTOMATIC',
            start_latitude=28.6139,
            start_longitude=77.2090,
            ended_at=ended_time,
            ended_reason='ENTRY'
        )

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertIsNotNone(student_data['last_ended_journey'])
        self.assertEqual(student_data['last_ended_journey']['ended_reason'], 'ENTRY')
        self.assertEqual(student_data['last_ended_journey']['creation_mode'], 'AUTOMATIC')

    def test_no_recently_ended_journey(self):
        """Test when no recently ended journey exists"""
        from tracking.models import StudentLatestLocation

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertIsNone(student_data['last_ended_journey'])

    def test_multiple_linked_students(self):
        """Test parent sees all linked students"""
        from tracking.models import StudentLatestLocation

        # Create another student
        student2 = CustomUser.objects.create_user(
            username='student2',
            email='student2@test.com',
            password='testpass123',
            role='STUDENT',
            home_latitude=28.6200,
            home_longitude=77.2200
        )

        StudentParentLink.objects.create(student=student2, parent=self.parent)

        # Create latest locations
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            capture_time=timezone.now()
        )
        StudentLatestLocation.objects.create(
            student=student2,
            latitude=28.6200,
            longitude=77.2200,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()

        self.assertEqual(len(data['students']), 2)
        usernames = [s['username'] for s in data['students']]
        self.assertIn('teststudent', usernames)
        self.assertIn('student2', usernames)

    def test_multiple_parents_linked_to_one_student(self):
        """Test multiple parents can see the same student"""
        from tracking.models import StudentLatestLocation

        # Create second parent
        parent2 = CustomUser.objects.create_user(
            username='parent2',
            email='parent2@test.com',
            password='testpass123',
            role='PARENT'
        )

        StudentParentLink.objects.create(student=self.student, parent=parent2)

        # Create latest location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            capture_time=timezone.now()
        )

        # First parent sees student
        self.client.login(username='testparent', password='testpass123')
        response1 = self.client.get('/api/parent/monitoring/')
        data1 = response1.json()
        self.assertEqual(len(data1['students']), 1)

        # Second parent sees student
        self.client.login(username='parent2', password='testpass123')
        response2 = self.client.get('/api/parent/monitoring/')
        data2 = response2.json()
        self.assertEqual(len(data2['students']), 1)

    # ==================== PHASE 6: PRIVACY ENFORCEMENT TESTS ====================

    def test_manual_location_update_rejected_when_sharing_paused(self):
        """Test manual location update is rejected when location sharing is paused"""
        from tracking.models import TravelSession

        self.student.location_sharing_paused = True
        self.student.save()

        # Create active manual session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='MANUAL',
            start_latitude=28.6139,
            start_longitude=77.2090,
            current_latitude=28.6139,
            current_longitude=77.2090
        )

        # Try to update location
        self.client.login(username='teststudent', password='testpass123')
        response = self.client.post(f'/api/tracking/sessions/{session.id}/location/', {
            'latitude': 28.6170,
            'longitude': 77.2170
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'LOCATION_SHARING_PAUSED')

    def test_manual_location_update_available_when_auto_disabled(self):
        """Test manual location update remains available when auto_journey_enabled=False"""
        from tracking.models import TravelSession

        self.student.auto_journey_enabled = False
        self.student.save()

        # Create active manual session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='MANUAL',
            start_latitude=28.6139,
            start_longitude=77.2090,
            current_latitude=28.6139,
            current_longitude=77.2090
        )

        # Update location should succeed
        self.client.login(username='teststudent', password='testpass123')
        response = self.client.post(f'/api/tracking/sessions/{session.id}/location/', {
            'latitude': 28.6170,
            'longitude': 77.2170
        })

        self.assertEqual(response.status_code, 200)
        session.refresh_from_db()
        self.assertEqual(float(session.current_latitude), 28.6170)

    def test_zone_detection_skipped_when_sharing_paused(self):
        """Test zone detection is skipped when location sharing is paused"""
        from tracking.models import StudentZoneState, StudentLatestLocation
        from tracking.utils import detect_zone_state

        self.student.location_sharing_paused = True
        self.student.save()

        # Create safe place
        safe_place = SafePlace.objects.create(
            student=self.student,
            created_by=self.parent,
            name='Home',
            address='123 Home St',
            latitude=28.6139,
            longitude=77.2090,
            radius_meters=100
        )

        # Call detect_zone_state directly
        server_time = timezone.now()
        result = detect_zone_state(
            student=self.student,
            latitude=28.6139,
            longitude=77.2090,
            accuracy_meters=10,
            capture_time=None,
            server_time=server_time
        )

        # Zone detection should be skipped (returns None)
        self.assertIsNone(result)

        # Location should NOT be stored when sharing is paused
        latest = StudentLatestLocation.objects.filter(student=self.student).first()
        self.assertIsNone(latest)

    def test_auto_journey_ends_when_sharing_paused(self):
        """Test active automatic journey ends when sharing is paused"""
        from tracking.models import TravelSession

        # Create active automatic session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='AUTOMATIC',
            start_latitude=28.6139,
            start_longitude=77.2090
        )

        # Pause sharing
        self.client.login(username='teststudent', password='testpass123')
        response = self.client.post('/api/student/settings/privacy/', {
            'location_sharing_paused': True
        })

        self.assertEqual(response.status_code, 200)

        # Session should be ended
        session.refresh_from_db()
        self.assertEqual(session.status, 'ENDED')
        self.assertEqual(session.ended_reason, 'PRIVACY_DISABLED')

    def test_auto_journey_ends_via_zone_detection_when_paused(self):
        """Test active automatic journey ends via zone detection when sharing is paused"""
        from tracking.models import TravelSession, StudentLatestLocation
        from tracking.utils import detect_zone_state

        # Create active automatic session
        session = TravelSession.objects.create(
            student=self.student,
            status='ACTIVE',
            creation_mode='AUTOMATIC',
            start_latitude=28.6139,
            start_longitude=77.2090
        )

        # Pause sharing
        self.student.location_sharing_paused = True
        self.student.save()

        # Call detect_zone_state directly
        server_time = timezone.now()
        result = detect_zone_state(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            accuracy_meters=10,
            capture_time=None,
            server_time=server_time
        )

        # Zone detection should be skipped (returns None)
        self.assertIsNone(result)

        # Session should be ended
        session.refresh_from_db()
        self.assertEqual(session.status, 'ENDED')
        self.assertEqual(session.ended_reason, 'PRIVACY_DISABLED')

        # Location should NOT be stored when sharing is paused
        latest = StudentLatestLocation.objects.filter(student=self.student).first()
        self.assertIsNone(latest)

    def test_auth_me_returns_privacy_settings(self):
        """Test auth_me returns privacy settings for students"""
        self.student.location_sharing_paused = True
        self.student.auto_journey_enabled = False
        self.student.save()

        self.client.login(username='teststudent', password='testpass123')
        response = self.client.get('/api/auth/me/')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['location_sharing_paused'])
        self.assertFalse(data['auto_journey_enabled'])

    def test_parent_monitoring_sharing_paused_status(self):
        """Test parent monitoring reports sharing paused status"""
        self.student.location_sharing_paused = True
        self.student.save()

        self.client.login(username='testparent', password='testpass123')
        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertTrue(student_data['location_sharing_paused'])
        self.assertEqual(student_data['location_status'], 'location_unavailable')
        self.assertIsNone(student_data['latest_location'])

    def test_parent_monitoring_sharing_active_status(self):
        """Test parent monitoring reports sharing active status"""
        from tracking.models import StudentLatestLocation

        self.student.location_sharing_paused = False
        self.student.save()

        # Create fresh location
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=timezone.now()
        )

        self.client.login(username='testparent', password='testpass123')
        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertFalse(student_data['location_sharing_paused'])
        self.assertIsNotNone(student_data['latest_location'])

    def test_parent_monitoring_location_unavailable_status(self):
        """Test parent monitoring reports location unavailable when stale"""
        from tracking.models import StudentLatestLocation

        self.student.location_sharing_paused = False
        self.student.save()

        # Create stale location
        stale_time = timezone.now() - timedelta(minutes=10)
        StudentLatestLocation.objects.create(
            student=self.student,
            latitude=28.6170,
            longitude=77.2170,
            capture_time=stale_time
        )
        StudentLatestLocation.objects.filter(student=self.student).update(server_time=stale_time)

        self.client.login(username='testparent', password='testpass123')
        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        self.assertFalse(student_data['location_sharing_paused'])
        self.assertTrue(student_data['location_is_stale'])

    def test_parent_monitoring_backward_compatibility(self):
        """Test existing parent monitoring fields remain unchanged"""
        self.client.login(username='testparent', password='testpass123')
        response = self.client.get('/api/parent/monitoring/')
        data = response.json()
        student_data = data['students'][0]

        # Existing fields should still be present
        self.assertIn('link_id', student_data)
        self.assertIn('student_id', student_data)
        self.assertIn('username', student_data)
        self.assertIn('full_name', student_data)
        self.assertIn('travel_active', student_data)
        self.assertIn('is_online', student_data)
        self.assertIn('session_id', student_data)
        self.assertIn('latest_location', student_data)
        self.assertIn('home_latitude', student_data)
        self.assertIn('home_longitude', student_data)

    def test_non_parent_access_denied(self):
        """Test non-parent cannot access monitoring endpoint"""
        self.client.logout()

        # Create student user
        student_user = CustomUser.objects.create_user(
            username='otherstudent',
            email='other@test.com',
            password='testpass123',
            role='STUDENT'
        )
        self.client.login(username='otherstudent', password='testpass123')

        response = self.client.get('/api/parent/monitoring/')

        self.assertEqual(response.status_code, 403)

    def test_parent_cannot_see_unlinked_students(self):
        """Test parent only sees linked students"""
        from tracking.models import StudentLatestLocation

        # Create unlinked student
        unlinked_student = CustomUser.objects.create_user(
            username='unlinked',
            email='unlinked@test.com',
            password='testpass123',
            role='STUDENT'
        )

        # Create latest location for unlinked student
        StudentLatestLocation.objects.create(
            student=unlinked_student,
            latitude=28.6200,
            longitude=77.2200,
            capture_time=timezone.now()
        )

        response = self.client.get('/api/parent/monitoring/')
        data = response.json()

        usernames = [s['username'] for s in data['students']]
        self.assertNotIn('unlinked', usernames)
        self.assertIn('teststudent', usernames)
