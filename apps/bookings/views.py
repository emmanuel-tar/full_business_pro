from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render,redirect
from django.contrib import messages
from .models import Guest,Booking
from .forms import BookingForm
from .services import validate_room_availability
from apps.rooms.models import Room
from apps.frontdesk.permissions import can_manage_reservations
from django.core.exceptions import PermissionDenied
@login_required
def booking_list(request):
 bookings=Booking.objects.select_related('guest','room').order_by('-created_at')
 return render(request,'bookings/list.html',{'bookings':bookings})
@login_required
@transaction.atomic
def booking_create(request):
 if not can_manage_reservations(request.user):
  raise PermissionDenied
 initial={'room':request.GET.get('room')} if request.GET.get('room') else None
 form=BookingForm(request.POST or None,initial=initial)
 if request.method=='POST' and form.is_valid():
  d=form.cleaned_data
  room=Room.objects.select_for_update().get(pk=d['room'].pk)
  try:
   validate_room_availability(room,d['check_in'],d['check_out'])
  except ValueError as error:
   messages.error(request,str(error))
  else:
   guest=Guest.objects.create(first_name=d['first_name'],last_name=d['last_name'],email=d['email'],phone=d['phone'])
   booking=Booking.objects.create(guest=guest,room=room,check_in=d['check_in'],check_out=d['check_out'],adults=d['adults'],children=d['children'],nightly_rate=room.effective_rate,notes=d['notes'],created_by=request.user)
   from apps.frontdesk.services import sync_room_occupancy
   sync_room_occupancy(room,request.user,'Reservation created')
   messages.success(request,f'Booking {booking.reference} created.'); return redirect('booking_list')
 return render(request,'bookings/form.html',{'form':form})
