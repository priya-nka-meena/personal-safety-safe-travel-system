from rest_framework import serializers
from .models import TravelSession, LocationHistory, StudentZoneState, ZoneTransitionEvent, StudentLatestLocation


class TravelSessionCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating a new travel session"""
    class Meta:
        model = TravelSession
        fields = [
            'id', 'student', 'parent', 'status',
            'start_latitude', 'start_longitude',
            'destination_latitude', 'destination_longitude',
            'started_at'
        ]
        read_only_fields = ['id', 'student', 'status', 'started_at']


class TravelSessionSerializer(serializers.ModelSerializer):
    """Serializer for reading travel session data"""
    student_username = serializers.CharField(source='student.username', read_only=True)
    parent_username = serializers.CharField(source='parent.username', read_only=True, allow_null=True)
    duration = serializers.SerializerMethodField()
    
    class Meta:
        model = TravelSession
        fields = [
            'id', 'student', 'student_username', 'parent', 'parent_username',
            'status', 'creation_mode', 'ended_reason',
            'start_latitude', 'start_longitude',
            'destination_latitude', 'destination_longitude',
            'current_latitude', 'current_longitude',
            'start_location_name', 'destination_location_name',
            'total_distance', 'duration',
            'started_at', 'ended_at', 'last_update_at'
        ]
        read_only_fields = ['started_at', 'last_update_at']

    def get_duration(self, obj):
        if obj.duration:
            return int(obj.duration.total_seconds())
        if obj.started_at and obj.ended_at:
            return int((obj.ended_at - obj.started_at).total_seconds())
        return None


class LocationHistorySerializer(serializers.ModelSerializer):
    """Serializer for location history points"""
    class Meta:
        model = LocationHistory
        fields = ['id', 'session', 'latitude', 'longitude', 'recorded_at', 'accuracy_meters']
        read_only_fields = ['id', 'recorded_at']


class LocationUpdateSerializer(serializers.Serializer):
    """Serializer for location updates"""
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False)
    accuracy_meters = serializers.FloatField(required=False, allow_null=True)


class DistanceRequestSerializer(serializers.Serializer):
    """Serializer for distance calculation requests"""
    parent_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False, required=False)
    parent_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False, required=False)


class StudentZoneStateSerializer(serializers.ModelSerializer):
    """Serializer for student zone state"""
    safe_place_name = serializers.CharField(source='current_safe_place.name', read_only=True, allow_null=True)
    candidate_safe_place_name = serializers.CharField(source='candidate_safe_place.name', read_only=True, allow_null=True)
    previous_safe_place_name = serializers.CharField(source='previous_safe_place.name', read_only=True, allow_null=True)
    
    class Meta:
        model = StudentZoneState
        fields = [
            'student', 'current_safe_place', 'safe_place_name', 'zone_status',
            'candidate_safe_place', 'candidate_safe_place_name', 'candidate_status',
            'confirmation_count', 'first_confirmation_time', 'latest_confirmation_time',
            'last_latitude', 'last_longitude', 'last_location_accuracy',
            'last_location_capture_time', 'last_location_server_time',
            'last_zone_entry_time', 'last_zone_exit_time',
            'previous_safe_place', 'previous_safe_place_name', 'updated_at'
        ]
        read_only_fields = ['updated_at']


class ZoneTransitionEventSerializer(serializers.ModelSerializer):
    """Serializer for zone transition events"""
    student_username = serializers.CharField(source='student.username', read_only=True)
    
    class Meta:
        model = ZoneTransitionEvent
        fields = [
            'id', 'student', 'student_username', 'transition_type',
            'safe_place', 'safe_place_name_snapshot',
            'latitude', 'longitude', 'accuracy_meters',
            'distance_from_center_meters', 'confirmed_at', 'travel_session'
        ]
        read_only_fields = ['id', 'confirmed_at']


class StudentLatestLocationSerializer(serializers.ModelSerializer):
    """Serializer for student latest location"""
    student_username = serializers.CharField(source='student.username', read_only=True)
    
    class Meta:
        model = StudentLatestLocation
        fields = [
            'student', 'student_username', 'latitude', 'longitude',
            'accuracy_meters', 'capture_time', 'server_time'
        ]
        read_only_fields = ['server_time']
