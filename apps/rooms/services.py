from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.models import Booking

from .models import ConfigurationAuditLog, Floor, Room, RoomType


class RoomConfigurationError(Exception):
    pass


ACTIVE_RESERVATION_STATUSES = ('pending', 'confirmed', 'checked_in')


def active_reservation_exists(room):
    return Booking.objects.filter(
        room=room,
        status__in=ACTIVE_RESERVATION_STATUSES,
        check_out__gt=timezone.localdate(),
    ).exists()


def validate_room_configuration_change(room, *, property_id=None, floor_id=None,
                                       room_type_id=None, is_active=None):
    if active_reservation_exists(room):
        if property_id is not None and property_id != room.property_id:
            raise RoomConfigurationError(
                'A room with an active or confirmed reservation cannot move properties.'
            )
        if floor_id is not None and floor_id != room.floor_id:
            raise RoomConfigurationError(
                'A room with an active or confirmed reservation cannot change floors.'
            )
        if room_type_id is not None and room_type_id != room.room_type_id:
            raise RoomConfigurationError(
                'A room with an active or confirmed reservation cannot change type.'
            )
        if is_active is False:
            raise RoomConfigurationError(
                'A room with an active or confirmed reservation cannot be deactivated.'
            )


def validate_room_relationships(property_id, floor, room_type):
    if floor.property_id != property_id:
        raise RoomConfigurationError('The selected floor does not belong to this property.')
    if room_type.property_id != property_id:
        raise RoomConfigurationError('The selected room type does not belong to this property.')
    if not floor.is_active:
        raise RoomConfigurationError('The selected floor is inactive.')
    if not room_type.is_active:
        raise RoomConfigurationError('The selected room type is inactive.')


def audit_configuration(property_obj, actor, entity_type, entity_id, action,
                        changes=None, notes=''):
    ConfigurationAuditLog.objects.create(
        property=property_obj,
        actor=actor,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        changes=changes or {},
        notes=notes,
    )


@transaction.atomic
def save_room(room, actor, *, property_obj, floor, room_type, cleaned_data):
    is_new = room.pk is None
    validate_room_relationships(property_obj.pk, floor, room_type)
    if room.pk:
        validate_room_configuration_change(
            room,
            property_id=property_obj.pk,
            floor_id=floor.pk,
            room_type_id=room_type.pk,
            is_active=cleaned_data.get('is_active'),
        )
    for field, value in cleaned_data.items():
        if field == 'amenities':
            continue
        setattr(room, field, value)
    room.property = property_obj
    room.floor = floor
    room.room_type = room_type
    room.save()
    room.amenities.set(cleaned_data.get('amenities', []))
    audit_configuration(
        property_obj,
        actor,
        'room',
        room.pk,
        'Room created' if is_new else 'Room updated',
        changes={key: str(value) for key, value in cleaned_data.items()},
    )
    return room


@transaction.atomic
def bulk_create_rooms(*, property_obj, floor, room_type, numbers, actor):
    validate_room_relationships(property_obj.pk, floor, room_type)
    existing = set(
        Room.objects.filter(property=property_obj, number__in=numbers).values_list(
            'number', flat=True
        )
    )
    duplicates = sorted(set(numbers) & existing)
    if duplicates:
        raise RoomConfigurationError(
            f"These room numbers already exist: {', '.join(duplicates)}"
        )
    rooms = [
        Room(
            property=property_obj,
            floor=floor,
            room_type=room_type,
            number=number,
            currency=room_type.currency,
            smoking_policy=room_type.smoking_policy,
            max_occupancy=room_type.max_occupancy,
            room_size=room_type.room_size,
            bed_configuration=room_type.bed_type,
        )
        for number in numbers
    ]
    created = Room.objects.bulk_create(rooms)
    audit_configuration(
        property_obj,
        actor,
        'room_batch',
        0,
        'Bulk rooms created',
        changes={'numbers': numbers, 'floor': floor.name, 'room_type': room_type.name},
    )
    return created
