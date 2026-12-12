import builtins
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.rooms.models import Room, RoomType


class Guest(models.Model):
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40)
    alternative_phone = models.CharField(max_length=40, blank=True)
    nationality = models.CharField(max_length=80, blank=True)
    address = models.TextField(blank=True)
    id_type = models.CharField(max_length=40, blank=True)
    id_number = models.CharField(max_length=80, blank=True)
    special_requests = models.TextField(blank=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f'{self.first_name} {self.last_name}'


class ReservationPolicy(models.Model):
    property = models.OneToOneField(
        'properties.Property',
        on_delete=models.CASCADE,
        related_name='reservation_policy',
    )
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    service_charge_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )
    pending_holds_inventory = models.BooleanField(default=True)
    arrival_grace_hours = models.PositiveSmallIntegerField(default=6)
    no_show_fee_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )

    def __str__(self):
        return f'Reservation policy: {self.property}'


class CorporateCustomer(models.Model):
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='corporate_customers',
    )
    company_name = models.CharField(max_length=160)
    billing_address = models.TextField(blank=True)
    billing_email = models.EmailField(blank=True)
    contact_name = models.CharField(max_length=120, blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    contact_email = models.EmailField(blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    credit_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    direct_billing_enabled = models.BooleanField(default=False)

    class Meta:
        ordering = ['company_name']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'company_name'],
                name='unique_corporate_customer_per_property',
            ),
        ]

    def __str__(self):
        return self.company_name


class CorporateRate(models.Model):
    customer = models.ForeignKey(
        CorporateCustomer,
        on_delete=models.CASCADE,
        related_name='contracted_rates',
    )
    room_type = models.ForeignKey(
        RoomType,
        on_delete=models.PROTECT,
        related_name='corporate_rates',
    )
    nightly_rate = models.DecimalField(max_digits=12, decimal_places=2)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['customer', 'room_type', 'starts_on']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_on__isnull=True) | models.Q(ends_on__gte=models.F('starts_on')),
                name='corporate_rate_valid_dates',
            ),
        ]

    def __str__(self):
        return f'{self.customer} / {self.room_type}: {self.nightly_rate}'


class GroupBooking(models.Model):
    reference = models.CharField(max_length=14, unique=True, editable=False)
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='group_bookings',
    )
    name = models.CharField(max_length=160)
    organization = models.CharField(max_length=160, blank=True)
    contact_name = models.CharField(max_length=120)
    contact_phone = models.CharField(max_length=40)
    contact_email = models.EmailField(blank=True)
    arrival_date = models.DateField()
    departure_date = models.DateField()
    room_count = models.PositiveSmallIntegerField(default=1)
    deposit_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_group_bookings',
    )
    created_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = uuid.uuid4().hex[:12].upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.reference} - {self.name}'


class PaymentMethod(models.Model):
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        related_name='reservation_payment_methods',
    )
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'code'],
                name='unique_payment_method_code_per_property',
            ),
        ]

    def __str__(self):
        return self.name


class Booking(models.Model):
    STATUS = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('checked_in', 'Checked In'),
        ('checked_out', 'Checked Out'),
        ('cancelled', 'Cancelled'),
        ('no_show', 'No-Show'),
        ('waitlisted', 'Waitlisted'),
    ]
    SOURCES = [
        ('direct', 'Direct'),
        ('phone', 'Phone'),
        ('walk_in', 'Walk-in'),
        ('corporate', 'Corporate'),
        ('ota', 'Online travel agency'),
        ('other', 'Other'),
    ]
    CHANNELS = [
        ('front_desk', 'Front desk'),
        ('website', 'Website'),
        ('phone', 'Phone'),
        ('email', 'Email'),
        ('ota', 'Online travel agency'),
        ('corporate', 'Corporate'),
        ('other', 'Other'),
    ]
    RESERVATION_TYPES = [
        ('individual', 'Individual'),
        ('group', 'Group allocation'),
        ('corporate', 'Corporate'),
        ('walk_in', 'Walk-in'),
    ]
    REFUND_STATUSES = [
        ('not_required', 'Not required'),
        ('pending', 'Pending'),
        ('processed', 'Processed'),
        ('failed', 'Failed'),
    ]

    reference = models.CharField(max_length=14, unique=True, editable=False)
    guest = models.ForeignKey(
        Guest, on_delete=models.PROTECT, related_name='bookings'
    )
    room = models.ForeignKey(
        Room, null=True, blank=True, on_delete=models.PROTECT, related_name='bookings'
    )
    room_type = models.ForeignKey(
        RoomType,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    group_booking = models.ForeignKey(
        GroupBooking,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='allocations',
    )
    corporate_customer = models.ForeignKey(
        CorporateCustomer,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    billing_to_corporate = models.BooleanField(default=False)
    booking_date = models.DateField(default=timezone.localdate)
    check_in = models.DateField()
    check_out = models.DateField()
    adults = models.PositiveSmallIntegerField(default=1)
    children = models.PositiveSmallIntegerField(default=0)
    nightly_rate = models.DecimalField(max_digits=12, decimal_places=2)
    room_subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    additional_guest_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    extra_bed_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    service_charge_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    discount_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default='NGN')
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20, choices=STATUS, default='confirmed', db_index=True
    )
    source = models.CharField(max_length=20, choices=SOURCES, default='direct')
    channel = models.CharField(
        max_length=20, choices=CHANNELS, default='front_desk'
    )
    reservation_type = models.CharField(
        max_length=20, choices=RESERVATION_TYPES, default='individual'
    )
    notes = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    cancellation_fee = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    deposit_retained = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    refund_status = models.CharField(
        max_length=20, choices=REFUND_STATUSES, default='not_required'
    )
    no_show_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='cancelled_bookings',
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    no_show_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_bookings',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['property', 'check_in', 'check_out'],
                name='booking_property_dates_idx',
            ),
            models.Index(
                fields=['room', 'status', 'check_in', 'check_out'],
                name='booking_room_dates_status_idx',
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(check_out__gt=models.F('check_in')),
                name='booking_checkout_after_checkin',
            ),
            models.CheckConstraint(
                condition=models.Q(adults__gte=1),
                name='booking_at_least_one_adult',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = uuid.uuid4().hex[:12].upper()
        if self.room_id:
            if not self.property_id:
                self.property_id = self.room.property_id
            if not self.room_type_id:
                self.room_type_id = self.room.room_type_id
        if self._state.adding and self.check_in and self.check_out:
            nights = (self.check_out - self.check_in).days
            self.room_subtotal = self.room_subtotal or nights * self.nightly_rate
            if not self.total_amount:
                self.total_amount = (
                    self.room_subtotal
                    + self.additional_guest_amount
                    + self.extra_bed_amount
                    + self.tax_amount
                    + self.service_charge_amount
                    - self.discount_amount
                )
        super().save(*args, **kwargs)

    @builtins.property
    def balance(self):
        return self.total_amount - self.amount_paid

    @builtins.property
    def nights(self):
        return (self.check_out - self.check_in).days

    def __str__(self):
        return self.reference


class CorporateInvoice(models.Model):
    STATUSES = [
        ('draft', 'Draft'),
        ('issued', 'Issued'),
        ('paid', 'Paid'),
        ('void', 'Void'),
    ]

    invoice_number = models.CharField(max_length=20, unique=True, editable=False)
    booking = models.OneToOneField(
        Booking,
        on_delete=models.PROTECT,
        related_name='corporate_invoice',
    )
    customer = models.ForeignKey(
        CorporateCustomer,
        on_delete=models.PROTECT,
        related_name='invoices',
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUSES, default='draft')
    issued_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_corporate_invoices',
    )
    created_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            self.invoice_number = f'INV-{uuid.uuid4().hex[:10].upper()}'
        super().save(*args, **kwargs)

    def __str__(self):
        return self.invoice_number
