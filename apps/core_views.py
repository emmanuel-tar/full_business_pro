from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count
from django.utils import timezone
from datetime import timedelta
from apps.rooms.models import Room
from apps.bookings.models import Booking

def home(request):
    rooms = Room.objects.filter(is_active=True).select_related('room_type')[:6]
    return render(request, 'website/home.html', {'rooms': rooms})

@login_required
def dashboard(request):
    today=timezone.localdate()
    rooms=Room.objects.filter(is_active=True)
    bookings=Booking.objects.all()
    context={
      'total_rooms':rooms.count(), 'available_rooms':rooms.filter(status='available').count(),
      'occupied_rooms':rooms.filter(status='occupied').count(), 'maintenance_rooms':rooms.filter(status='out_of_order').count(),
      'arrivals':bookings.filter(check_in=today,status__in=['confirmed','checked_in']).count(),
      'departures':bookings.filter(check_out=today,status='checked_in').count(),
      'active_bookings':bookings.filter(status__in=['confirmed','checked_in']).count(),
      'recent_bookings':bookings.select_related('guest','room').order_by('-created_at')[:8],
      'occupancy': round((rooms.filter(status='occupied').count()/rooms.count()*100),1) if rooms.exists() else 0,
    }
    return render(request,'dashboard/index.html',context)
