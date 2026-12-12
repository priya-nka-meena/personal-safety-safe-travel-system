from django.db import models
import uuid

# ==================== SYSTEM ARCHITECTURE ====================
# This system is organized into four core modules:
# 1. Student Live Tracking (dynamic GPS stream) - tracking.TravelSession, tracking.LocationHistory
# 2. Parent Home Location (static reference) - CustomUser.parent_home_latitude/longitude
# 3. SOS System (event-based emergency lifecycle) - core.SOSAlert with resolution fields
# 4. Travel History (time-series location logs) - core.LiveLocation (legacy), tracking.LocationHistory
# =============================================================


class TravelSession(models.Model):
    """
    MODULE 1: Student Live Tracking (dynamic GPS stream)
    Enhanced travel session model for real-time student tracking
    
    Features:
    - UUID-based primary key for security
    - Start/end location tracking
    - Current location updates
    - Session status management (ACTIVE, ENDED, EXPIRED)
    - Parent linkage for monitoring
    - Creation mode (MANUAL/AUTOMATIC) for Phase 4
    """
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('ENDED', 'Ended'),
        ('EXPIRED', 'Expired'),
    ]
    
    CREATION_MODE_CHOICES = [
        ('MANUAL', 'Manual'),
        ('AUTOMATIC', 'Automatic'),
    ]
    
    ENDED_REASON_CHOICES = [
        (None, 'Normal'),
        ('MANUAL', 'Manual end'),
        ('ENTRY', 'Safe zone entry'),
        ('TIMEOUT', 'Stale session timeout'),
        ('PRIVACY_DISABLED', 'Privacy settings disabled'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        'core.CustomUser',
        on_delete=models.CASCADE,
        related_name='tracking_sessions',
        limit_choices_to={'role': 'STUDENT'}
    )
    parent = models.ForeignKey(
        'core.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='monitored_sessions',
        limit_choices_to={'role': 'PARENT'}
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='ACTIVE')
    
    # Phase 4: Creation mode and ending reason
    creation_mode = models.CharField(
        max_length=20,
        choices=CREATION_MODE_CHOICES,
        default='MANUAL'
    )
    ended_reason = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        choices=ENDED_REASON_CHOICES
    )
    
    # Start location
    start_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    start_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    
    # Destination (optional)
    destination_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destination_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    
    # Current location (updated during travel)
    current_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    current_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    
    # Human-readable location names (for travel history display)
    start_location_name = models.CharField(max_length=255, null=True, blank=True)
    destination_location_name = models.CharField(max_length=255, null=True, blank=True)
    
    # Journey statistics (calculated when session ends)
    total_distance = models.FloatField(null=True, blank=True, help_text='Total distance in kilometers')
    duration = models.DurationField(null=True, blank=True, help_text='Journey duration')
    
    # Timestamps
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    last_update_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Travel Session'
        verbose_name_plural = 'Travel Sessions'
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['student', 'status']),
            models.Index(fields=['status', 'last_update_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['student'],
                condition=models.Q(status='ACTIVE'),
                name='single_active_session_per_student'
            )
        ]
    
    def __str__(self):
        return f"Session {self.id} - {self.student.username} ({self.status})"


class LocationHistory(models.Model):
    """
    MODULE 4: Travel History (time-series location logs)
    Historical location points for a travel session
    
    Features:
    - Time-series GPS coordinates
    - Accuracy metrics
    - Indexed for efficient querying
    """
    id = models.BigAutoField(primary_key=True)
    session = models.ForeignKey(
        TravelSession,
        on_delete=models.CASCADE,
        related_name='history'
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    recorded_at = models.DateTimeField(auto_now_add=True)
    accuracy_meters = models.FloatField(null=True, blank=True)
    
    class Meta:
        verbose_name = 'Location History'
        verbose_name_plural = 'Location Histories'
        ordering = ['recorded_at']
        indexes = [
            models.Index(fields=['session', 'recorded_at']),
        ]
    
    def __str__(self):
        return f"Location at ({self.latitude}, {self.longitude}) - {self.recorded_at}"


class StudentZoneState(models.Model):
    """
    MODULE 5: Safe-Zone Detection (Phase 3)
    Tracks the current safe-zone state for each student.
    One record per student (OneToOne relationship).
    
    Features:
    - Current confirmed zone state
    - Candidate state for confirmation logic
    - Last known location (independent of TravelSession)
    - Transition tracking
    """
    ZONE_STATUS_CHOICES = [
        ('OUTSIDE', 'Outside all zones'),
        ('INSIDE', 'Inside a zone'),
        ('UNKNOWN', 'Unknown/insufficient data'),
    ]
    
    student = models.OneToOneField(
        'core.CustomUser',
        on_delete=models.CASCADE,
        related_name='zone_state',
        limit_choices_to={'role': 'STUDENT'}
    )
    
    # Current confirmed zone state
    current_safe_place = models.ForeignKey(
        'core.SafePlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='current_occupants'
    )
    zone_status = models.CharField(
        max_length=20,
        choices=ZONE_STATUS_CHOICES,
        default='UNKNOWN'
    )
    
    # Candidate state for confirmation logic
    candidate_safe_place = models.ForeignKey(
        'core.SafePlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='candidate_occupants'
    )
    candidate_status = models.CharField(
        max_length=20,
        choices=ZONE_STATUS_CHOICES,
        null=True,
        blank=True
    )
    confirmation_count = models.PositiveIntegerField(default=0)
    first_confirmation_time = models.DateTimeField(null=True, blank=True)
    latest_confirmation_time = models.DateTimeField(null=True, blank=True)
    
    # Last known location (independent of TravelSession)
    last_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    last_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    last_location_accuracy = models.FloatField(null=True, blank=True)
    last_location_capture_time = models.DateTimeField(null=True, blank=True)  # Phone's timestamp
    last_location_server_time = models.DateTimeField(null=True, blank=True)  # Server receipt time
    
    # Transition tracking
    last_zone_entry_time = models.DateTimeField(null=True, blank=True)
    last_zone_exit_time = models.DateTimeField(null=True, blank=True)
    previous_safe_place = models.ForeignKey(
        'core.SafePlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='previous_occupants'
    )
    
    # Timestamps
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Student Zone State'
        verbose_name_plural = 'Student Zone States'
        indexes = [
            models.Index(fields=['student', 'zone_status']),
            models.Index(fields=['current_safe_place']),
        ]
    
    def __str__(self):
        return f"Zone State - {self.student.username} ({self.zone_status})"


class ZoneTransitionEvent(models.Model):
    """
    MODULE 5: Safe-Zone Detection (Phase 3)
    Records each confirmed zone entry/exit event.
    SafePlace deletion does NOT delete historical events (SET_NULL with name snapshot).
    
    Features:
    - Transition type (ENTRY/EXIT)
    - SafePlace reference with name snapshot for historical preservation
    - Location at confirmation time
    - Confirmation timestamp (when confirmed, not exact crossing)
    - Travel session reference (for Phase 4 integration)
    """
    TRANSITION_TYPES = [
        ('ENTRY', 'Entered a safe zone'),
        ('EXIT', 'Exited a safe zone'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        'core.CustomUser',
        on_delete=models.CASCADE,
        related_name='zone_transitions',
        limit_choices_to={'role': 'STUDENT'}
    )
    
    transition_type = models.CharField(max_length=10, choices=TRANSITION_TYPES)
    safe_place = models.ForeignKey(
        'core.SafePlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transitions'
    )
    # Snapshot of safe place name for historical preservation
    safe_place_name_snapshot = models.CharField(max_length=100, null=True, blank=True)
    
    # Location at confirmation time
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy_meters = models.FloatField(null=True, blank=True)
    
    # Distance from zone center at confirmation
    distance_from_center_meters = models.FloatField()
    
    # Confirmation timestamp (when we confirmed the transition, not exact crossing)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    
    # Travel session reference (for Phase 4 integration)
    travel_session = models.ForeignKey(
        'TravelSession',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='zone_transitions'
    )
    
    class Meta:
        verbose_name = 'Zone Transition Event'
        verbose_name_plural = 'Zone Transition Events'
        ordering = ['-confirmed_at']
        indexes = [
            models.Index(fields=['student', 'confirmed_at']),
            models.Index(fields=['safe_place', 'confirmed_at']),
            models.Index(fields=['travel_session']),
        ]
    
    def save(self, *args, **kwargs):
        # Snapshot safe place name for historical preservation
        if self.safe_place:
            self.safe_place_name_snapshot = self.safe_place.name
        super().save(*args, **kwargs)
    
    def __str__(self):
        place_name = self.safe_place_name_snapshot or 'Unknown'
        return f"{self.transition_type} {place_name} - {self.student.username}"


class StudentLatestLocation(models.Model):
    """
    MODULE 5: Safe-Zone Detection (Phase 3)
    Stores the latest valid student location independently of TravelSession.
    Used by parent monitoring.
    
    Features:
    - Latest GPS coordinates
    - Accuracy metrics
    - Capture time (phone's timestamp) and server time
    """
    student = models.OneToOneField(
        'core.CustomUser',
        on_delete=models.CASCADE,
        related_name='latest_location',
        limit_choices_to={'role': 'STUDENT'}
    )
    
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy_meters = models.FloatField(null=True, blank=True)
    capture_time = models.DateTimeField()  # Phone's timestamp
    server_time = models.DateTimeField(auto_now=True)  # Server receipt time
    
    class Meta:
        verbose_name = 'Student Latest Location'
        verbose_name_plural = 'Student Latest Locations'
        indexes = [
            models.Index(fields=['student', 'server_time']),
        ]
    
    def __str__(self):
        return f"Latest Location - {self.student.username}"
