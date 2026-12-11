from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone

class ExpenseCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    def __str__(self): return self.name

class Expense(models.Model):
    PAYMENT_METHODS = [('cash','Cash'),('transfer','Bank transfer'),('pos','POS'),('card','Card')]
    STATUS = [('pending','Pending approval'),('approved','Approved'),('rejected','Rejected')]
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name='expenses')
    description = models.CharField(max_length=220)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    expense_date = models.DateField(default=timezone.localdate, db_index=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default='cash')
    reference = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='created_expenses')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_expenses')
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    class Meta: ordering = ['-expense_date','-created_at']
    def __str__(self): return f'{self.description} - {self.amount}'

class CashierShift(models.Model):
    STATUS = [('open','Open'),('closed','Closed')]
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cashier_shifts')
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    opening_float = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    closing_cash = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    expected_cash = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    variance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default='open')
    notes = models.TextField(blank=True)
    def __str__(self): return f'{self.cashier} - {self.opened_at:%Y-%m-%d %H:%M}'

class NightAudit(models.Model):
    STATUS = [('open','Open'),('closed','Closed')]
    business_date = models.DateField(unique=True)
    room_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    other_charges = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    collections = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    approved_expenses = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    occupied_rooms = models.PositiveIntegerField(default=0)
    total_active_rooms = models.PositiveIntegerField(default=0)
    closing_notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default='open')
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='prepared_night_audits')
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='closed_night_audits')
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    @property
    def net_cash_movement(self): return self.collections - self.approved_expenses
    def __str__(self): return f'Night audit {self.business_date}'
