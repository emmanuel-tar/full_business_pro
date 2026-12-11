import builtins

from django.conf import settings
from django.db import models


class Amenity(models.Model):
    name = models.CharField(max_length=80, unique=True)
    icon = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Floor(models.Model):
    property = models.ForeignKey(
        'properties.Property', on_delete=models.PROTECT, related_name='floors'
    )
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=20)
    number = models.IntegerField()
    description = models.TextField(blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_floors',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['property', 'number', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'code'], name='unique_floor_code_per_property'
            ),
            models.UniqueConstraint(
                fields=['property', 'number'], name='unique_floor_number_per_property'
            ),
        ]
        indexes = [
            models.Index(fields=['property', 'number'], name='floor_property_number_idx'),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class RoomType(models.Model):
    BED_TYPES = [
        ('single', 'Single'),
        ('double', 'Double'),
        ('queen', 'Queen'),
        ('king', 'King'),
        ('twin', 'Twin'),
        ('bunk', 'Bunk'),
        ('sofa_bed', 'Sofa bed'),
    ]
    BATHROOM_TYPES = [
        ('ensuite', 'En-suite'),
        ('shared', 'Shared'),
        ('bathroom_with_bathtub', 'Bathroom with bathtub'),
        ('walk_in_shower', 'Walk-in shower'),
        ('combined', 'Combined bath and shower'),
    ]
    SMOKING_POLICIES = [
        ('non_smoking', 'Non-smoking'),
        ('smoking', 'Smoking'),
        ('designated', 'Designated smoking areas'),
    ]
    VIEW_TYPES = [
        ('city', 'City view'),
        ('garden', 'Garden view'),
        ('pool', 'Pool view'),
        ('sea', 'Sea view'),
        ('mountain', 'Mountain view'),
        ('courtyard', 'Courtyard view'),
        ('no_view', 'No view'),
    ]

    property = models.ForeignKey(
        'properties.Property', on_delete=models.PROTECT, related_name='room_types'
    )
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=20)
    short_description = models.CharField(max_length=180, blank=True)
    description = models.TextField(blank=True)
    base_rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default='NGN')
    max_occupancy = models.PositiveSmallIntegerField(default=2)
    adult_capacity = models.PositiveSmallIntegerField(default=2)
    children_capacity = models.PositiveSmallIntegerField(default=0)
    bed_type = models.CharField(max_length=20, choices=BED_TYPES, default='double')
    number_of_beds = models.PositiveSmallIntegerField(default=1)
    room_size = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True
    )
    bathroom_configuration = models.CharField(
        max_length=30, choices=BATHROOM_TYPES, default='ensuite'
    )
    smoking_policy = models.CharField(
        max_length=20, choices=SMOKING_POLICIES, default='non_smoking'
    )
    view_type = models.CharField(
        max_length=20, choices=VIEW_TYPES, default='city'
    )
    image = models.ImageField(upload_to='room-types/', blank=True)
    additional_guest_charge = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    extra_bed_available = models.BooleanField(default=False)
    amenities = models.ManyToManyField(Amenity, blank=True, related_name='room_types')
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['property', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'code'], name='unique_room_type_code_per_property'
            ),
            models.UniqueConstraint(
                fields=['property', 'name'], name='unique_room_type_name_per_property'
            ),
        ]
        indexes = [
            models.Index(fields=['property', 'code'], name='room_type_property_code_idx'),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class Room(models.Model):
    STATUS = [
        ('available', 'Available'),
        ('reserved', 'Reserved'),
        ('occupied', 'Occupied'),
        ('out_of_order', 'Out of Order'),
    ]
    HOUSEKEEPING_STATUS = [
        ('clean', 'Clean'),
        ('dirty', 'Dirty'),
        ('cleaning', 'Cleaning'),
        ('inspected', 'Inspected'),
    ]
    MAINTENANCE_STATUS = [
        ('operational', 'Operational'),
        ('maintenance', 'Under maintenance'),
        ('out_of_order', 'Out of order'),
    ]
    SMOKING_POLICIES = RoomType.SMOKING_POLICIES

    property = models.ForeignKey(
        'properties.Property', on_delete=models.PROTECT, related_name='rooms'
    )
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=80, blank=True)
    room_type = models.ForeignKey(
        RoomType, on_delete=models.PROTECT, related_name='rooms'
    )
    floor = models.ForeignKey(Floor, on_delete=models.PROTECT, related_name='rooms')
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='rooms/', blank=True)
    rate_override = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    currency = models.CharField(max_length=3, blank=True)
    additional_guest_charge = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    max_occupancy = models.PositiveSmallIntegerField(null=True, blank=True)
    bed_configuration = models.CharField(max_length=120, blank=True)
    room_size = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True
    )
    amenities = models.ManyToManyField(Amenity, blank=True, related_name='rooms')
    status = models.CharField(max_length=20, choices=STATUS, default='available')
    housekeeping_status = models.CharField(
        max_length=20, choices=HOUSEKEEPING_STATUS, default='clean'
    )
    maintenance_status = models.CharField(
        max_length=20,
        choices=MAINTENANCE_STATUS,
        default='operational',
    )
    smoking_policy = models.CharField(
        max_length=20, choices=SMOKING_POLICIES, blank=True
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['property', 'floor__number', 'number']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'number'], name='unique_room_number_per_property'
            ),
            models.CheckConstraint(
                condition=models.Q(rate_override__isnull=True) | models.Q(rate_override__gte=0),
                name='room_rate_override_non_negative',
            ),
        ]
        indexes = [
            models.Index(fields=['property', 'number'], name='room_property_number_idx'),
            models.Index(fields=['property', 'floor'], name='room_property_floor_idx'),
            models.Index(fields=['property', 'room_type'], name='room_property_type_idx'),
        ]

    @builtins.property
    def effective_rate(self):
        return self.rate_override if self.rate_override is not None else self.room_type.base_rate

    @builtins.property
    def effective_currency(self):
        return self.currency or self.room_type.currency

    @builtins.property
    def effective_additional_guest_charge(self):
        if self.additional_guest_charge is not None:
            return self.additional_guest_charge
        return self.room_type.additional_guest_charge

    @builtins.property
    def effective_max_occupancy(self):
        return self.max_occupancy or self.room_type.max_occupancy

    @builtins.property
    def effective_room_size(self):
        return self.room_size if self.room_size is not None else self.room_type.room_size

    @builtins.property
    def effective_smoking_policy(self):
        return self.smoking_policy or self.room_type.smoking_policy

    def __str__(self):
        return f'{self.number} - {self.room_type.name}'


class MaintenanceIssue(models.Model):
    STATUS = [
        ('reported', 'Reported'),
        ('assigned', 'Assigned'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('cancelled', 'Cancelled'),
    ]
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name='maintenance_issues')
    title = models.CharField(max_length=120)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS, default='reported')
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='reported_maintenance_issues',
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_maintenance_issues',
    )
    reported_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-reported_at']

    def __str__(self):
        return f'{self.room.number}: {self.title}'


class ConfigurationAuditLog(models.Model):
    property = models.ForeignKey(
        'properties.Property', on_delete=models.PROTECT, related_name='configuration_audit_logs'
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='configuration_audit_logs'
    )
    entity_type = models.CharField(max_length=40)
    entity_id = models.PositiveIntegerField()
    action = models.CharField(max_length=80)
    changes = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['property', 'entity_type', 'entity_id'],
                name='config_audit_entity_idx',
            ),
        ]
