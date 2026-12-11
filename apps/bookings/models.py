from django.db import models
from django.conf import settings
from django.utils import timezone
from apps.rooms.models import Room
import uuid
class Guest(models.Model):
    first_name=models.CharField(max_length=80); last_name=models.CharField(max_length=80)
    email=models.EmailField(blank=True); phone=models.CharField(max_length=40); address=models.TextField(blank=True)
    id_type=models.CharField(max_length=40,blank=True); id_number=models.CharField(max_length=80,blank=True)
    def __str__(self): return f'{self.first_name} {self.last_name}'
class Booking(models.Model):
    STATUS=[('pending','Pending'),('confirmed','Confirmed'),('checked_in','Checked In'),('checked_out','Checked Out'),('cancelled','Cancelled'),('no_show','No Show')]
    reference=models.CharField(max_length=14,unique=True,editable=False)
    guest=models.ForeignKey(Guest,on_delete=models.PROTECT,related_name='bookings'); room=models.ForeignKey(Room,on_delete=models.PROTECT,related_name='bookings')
    check_in=models.DateField(); check_out=models.DateField(); adults=models.PositiveSmallIntegerField(default=1); children=models.PositiveSmallIntegerField(default=0)
    nightly_rate=models.DecimalField(max_digits=12,decimal_places=2); total_amount=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    amount_paid=models.DecimalField(max_digits=12,decimal_places=2,default=0); status=models.CharField(max_length=20,choices=STATUS,default='confirmed')
    notes=models.TextField(blank=True); created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(default=timezone.now)
    def save(self,*args,**kwargs):
        if not self.reference: self.reference=uuid.uuid4().hex[:10].upper()
        if self.check_in and self.check_out and self.nightly_rate: self.total_amount=(self.check_out-self.check_in).days*self.nightly_rate
        super().save(*args,**kwargs)
    @property
    def balance(self): return self.total_amount-self.amount_paid
    @property
    def nights(self): return (self.check_out-self.check_in).days
    def __str__(self): return self.reference
