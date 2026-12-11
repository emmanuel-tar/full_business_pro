from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.bookings.services import overlapping_bookings, validate_room_availability
from apps.rooms.models import Room

from .models import GuestFolio, HousekeepingTask, RoomStatusLog


class RoomOperationError(Exception):
    pass


def _audit(room, actor, action, old_occupancy, old_housekeeping, notes=''):
    RoomStatusLog.objects.create(
        room=room,
        changed_by=actor,
        action=action,
        old_status=old_occupancy,
        new_status=room.status,
        previous_housekeeping=old_housekeeping,
        new_housekeeping=room.housekeeping_status,
        reason=notes,
    )


def update_room_state(
    room, actor, action, *, occupancy=None, housekeeping=None, notes=''
):
    old_occupancy = room.status
    old_housekeeping = room.housekeeping_status
    if occupancy is not None:
        room.status = occupancy
    if housekeeping is not None:
        room.housekeeping_status = housekeeping
    update_fields = []
    if occupancy is not None:
        update_fields.append('status')
    if housekeeping is not None:
        update_fields.append('housekeeping_status')
    room.save(update_fields=update_fields)
    _audit(room, actor, action, old_occupancy, old_housekeeping, notes)


def sync_room_occupancy(room, actor, notes=''):
    if room.status == 'out_of_order':
        return
    today = timezone.localdate()
    checked_in = Booking.objects.filter(
        room=room, status='checked_in', check_in__lte=today, check_out__gt=today
    ).exists()
    reserved = Booking.objects.filter(
        room=room,
        status__in=('pending', 'confirmed'),
        check_in__lte=today,
        check_out__gt=today,
    ).exists()
    future = Booking.objects.filter(
        room=room,
        status__in=('pending', 'confirmed'),
        check_in__gt=today,
        check_out__gt=today,
    ).exists()
    occupancy = 'occupied' if checked_in else 'reserved' if reserved or future else 'available'
    if room.status != occupancy:
        update_room_state(
            room, actor, 'Occupancy synchronized', occupancy=occupancy, notes=notes,
        )


@transaction.atomic
def check_in_booking(booking_id, actor):
    booking = Booking.objects.select_for_update().select_related(
        'guest', 'room', 'room__room_type'
    ).get(pk=booking_id)
    if booking.status != 'confirmed':
        raise RoomOperationError('Only confirmed reservations can be checked in.')
    today = timezone.localdate()
    if booking.check_out <= today:
        raise RoomOperationError('This reservation has already passed its check-out date.')
    room = Room.objects.select_for_update().get(pk=booking.room_id)
    if room.status not in ('available', 'reserved'):
        raise RoomOperationError('The assigned room is not available for check-in.')
    if room.housekeeping_status not in ('clean', 'inspected'):
        raise RoomOperationError('The assigned room is not ready for guests.')
    if Booking.objects.filter(room=room, status='checked_in').exclude(pk=booking.pk).exists():
        raise RoomOperationError('Another guest is already checked into this room.')
    booking.status = 'checked_in'
    booking.save(update_fields=['status'])
    update_room_state(
        room, actor, 'Guest checked in', occupancy='occupied',
        notes=f'Booking {booking.reference}',
    )
    GuestFolio.objects.get_or_create(booking=booking)
    return booking


@transaction.atomic
def check_out_booking(booking_id, actor):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status != 'checked_in':
        raise RoomOperationError('Only checked-in guests can check out.')
    folio, _ = GuestFolio.objects.get_or_create(booking=booking)
    balance = folio.balance
    if balance > Decimal('0.00'):
        raise RoomOperationError(
            f'Checkout blocked: outstanding folio balance is ₦{balance:,.2f}.'
        )
    booking.status = 'checked_out'
    booking.save(update_fields=['status'])
    folio.closed_at = timezone.now()
    folio.save(update_fields=['closed_at'])
    room = Room.objects.select_for_update().get(pk=booking.room_id)
    update_room_state(
        room, actor, 'Guest checked out', occupancy='available', housekeeping='dirty',
        notes=f'Booking {booking.reference}; cleaning required',
    )
    HousekeepingTask.objects.update_or_create(
        booking=booking,
        defaults={
            'room': room,
            'status': 'pending',
            'notes': 'Checkout cleaning',
            'completed_at': None,
        },
    )
    sync_room_occupancy(room, actor, 'Future reservation detected after checkout')
    return booking


@transaction.atomic
def extend_stay(booking_id, new_check_out, actor):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status != 'checked_in':
        raise RoomOperationError('Only checked-in stays can be extended.')
    if new_check_out <= booking.check_out:
        raise RoomOperationError('The new check-out date must be after the current check-out date.')
    room = Room.objects.select_for_update().get(pk=booking.room_id)
    validate_room_availability(room, booking.check_in, new_check_out, booking)
    old_check_out = booking.check_out
    booking.check_out = new_check_out
    booking.save(update_fields=['check_out', 'total_amount'])
    RoomStatusLog.objects.create(
        room=room,
        changed_by=actor,
        action='Stay extended',
        old_status=room.status,
        new_status=room.status,
        previous_housekeeping=room.housekeeping_status,
        new_housekeeping=room.housekeeping_status,
        reason=f'Check-out changed from {old_check_out} to {new_check_out}',
    )
    return booking


@transaction.atomic
def change_room(booking_id, new_room_id, actor, reason=''):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status != 'checked_in':
        raise RoomOperationError('Room transfers are only available for checked-in guests.')
    old_room = Room.objects.select_for_update().get(pk=booking.room_id)
    new_room = Room.objects.select_for_update().get(pk=new_room_id)
    if old_room.pk == new_room.pk:
        raise RoomOperationError('Select a different room.')
    validate_room_availability(new_room, booking.check_in, booking.check_out, booking)
    booking.room = new_room
    booking.save(update_fields=['room'])
    update_room_state(
        old_room, actor, 'Guest transferred out', occupancy='available',
        housekeeping='dirty', notes=reason or 'Guest room transfer',
    )
    HousekeepingTask.objects.update_or_create(
        booking=booking,
        defaults={'room': old_room, 'status': 'pending', 'notes': 'Transfer cleaning'},
    )
    update_room_state(
        new_room, actor, 'Guest transferred in', occupancy='occupied',
        notes=reason or 'Guest room transfer',
    )
    sync_room_occupancy(old_room, actor, 'Room released after transfer')
    return booking


def mark_room_out_of_order(room, actor, issue, notes=''):
    if Booking.objects.filter(
        room=room,
        status__in=('pending', 'confirmed', 'checked_in'),
        check_out__gt=timezone.localdate(),
    ).exists():
        raise RoomOperationError(
            'A room with an active or upcoming reservation cannot be marked out of order.'
        )
    update_room_state(
        room, actor, 'Room marked out of order', occupancy='out_of_order',
        notes=notes or f'Maintenance issue: {issue.title}',
    )


def restore_room(room, actor, notes=''):
    if room.status != 'out_of_order':
        raise RoomOperationError('Only out-of-order rooms can be restored.')
    update_room_state(
        room, actor, 'Room restored', occupancy='available',
        housekeeping='inspected', notes=notes,
    )
    sync_room_occupancy(room, actor, 'Room restored and reservation state synchronized')
