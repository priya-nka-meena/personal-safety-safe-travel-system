from django.test import TestCase
from django.contrib.auth import get_user_model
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
