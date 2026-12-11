from django.conf import settings
from django.db import models
from django.utils import timezone

class GuestFolio(models.Model):
    booking = models.OneToOneField('bookings.Booking', on_delete=models.PROTECT, related_name='folio')
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    @property
    def charges_total(self):
        return sum((x.amount for x in self.entries.filter(entry_type='charge')), start=0)

    @property
    def payments_total(self):
        return sum((x.amount for x in self.entries.filter(entry_type='payment')), start=0)

    @property
    def balance(self):
        refunds = sum((x.amount for x in self.entries.filter(entry_type='refund')), start=0)
        return self.charges_total + refunds - self.payments_total

    def __str__(self):
        return f'Folio {self.booking.reference}'

class FolioEntry(models.Model):
    TYPES = [('charge', 'Charge'), ('payment', 'Payment'), ('refund', 'Refund')]
    PAYMENT_METHODS = [('cash','Cash'),('transfer','Bank transfer'),('pos','POS'),('card','Card'),('online','Online')]
    folio = models.ForeignKey(GuestFolio, on_delete=models.CASCADE, related_name='entries')
    entry_type = models.CharField(max_length=12, choices=TYPES)
    description = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, blank=True)
    reference = models.CharField(max_length=80, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_entry_type_display()}: {self.description}'

class RoomStatusLog(models.Model):
    room = models.ForeignKey('rooms.Room', on_delete=models.CASCADE, related_name='status_history')
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    action = models.CharField(max_length=80, default='Room status changed')
    previous_housekeeping = models.CharField(max_length=20, blank=True)
    new_housekeeping = models.CharField(max_length=20, blank=True)
    reason = models.CharField(max_length=180, blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

class HousekeepingTask(models.Model):
    STATUSES = [('pending','Pending'),('assigned','Assigned'),('in_progress','In progress'),('completed','Completed'),('inspected','Inspected')]
    room = models.ForeignKey('rooms.Room', on_delete=models.PROTECT, related_name='housekeeping_tasks')
    booking = models.ForeignKey('bookings.Booking', null=True, blank=True, on_delete=models.SET_NULL)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=STATUSES, default='pending')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
