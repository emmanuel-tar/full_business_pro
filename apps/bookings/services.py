from django.db.models import Q

from .models import Booking


ACTIVE_BOOKING_STATUSES = ('pending', 'confirmed', 'checked_in')


def overlapping_bookings(room, check_in, check_out, exclude_booking=None):
    queryset = Booking.objects.filter(
        room=room,
        status__in=ACTIVE_BOOKING_STATUSES,
        check_in__lt=check_out,
        check_out__gt=check_in,
    )
    if exclude_booking is not None:
        queryset = queryset.exclude(pk=exclude_booking.pk)
    return queryset


def validate_room_availability(room, check_in, check_out, exclude_booking=None):
    if not room.is_active:
        raise ValueError('This room is inactive.')
    if room.status == 'out_of_order':
        raise ValueError('This room is out of order.')
    if room.status == 'occupied' and (
        exclude_booking is None or exclude_booking.room_id != room.pk
    ):
        raise ValueError('This room is currently occupied.')
    if overlapping_bookings(room, check_in, check_out, exclude_booking).exists():
        raise ValueError('This room is already booked for the selected dates.')
