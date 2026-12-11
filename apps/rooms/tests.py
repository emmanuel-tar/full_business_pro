from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.bookings.models import Booking, Guest
from apps.properties.models import Property

from .forms import BulkRoomCreateForm, FloorForm, RoomForm, RoomTypeForm
from .models import Floor, Room, RoomType
from .services import (
    RoomConfigurationError,
    bulk_create_rooms,
    save_room,
    validate_room_configuration_change,
)


class RoomConfigurationTestCase(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username='room-manager',
            password='test-password',
            role='manager',
        )
        self.receptionist = User.objects.create_user(
            username='room-receptionist',
            password='test-password',
            role='receptionist',
        )
        self.property = Property.objects.create(name='Main Hotel')
        self.other_property = Property.objects.create(name='Second Hotel')
        self.floor = Floor.objects.create(
            property=self.property,
            name='First Floor',
            code='F1',
            number=1,
        )
        self.room_type = RoomType.objects.create(
            property=self.property,
            name='Standard',
            code='STD',
            base_rate=Decimal('30000.00'),
            currency='NGN',
            max_occupancy=2,
            adult_capacity=2,
        )
        self.room = Room.objects.create(
            property=self.property,
            number='101',
            room_type=self.room_type,
            floor=self.floor,
            status='available',
            housekeeping_status='clean',
        )
        self.client.force_login(self.manager)

    def test_room_type_creation(self):
        response = self.client.post(
            reverse('room_type_create'),
            {
                'property': self.property.pk,
                'name': 'Deluxe',
                'code': 'DLX',
                'short_description': 'A spacious deluxe room',
                'description': 'A complete deluxe room description.',
                'base_rate': '45000',
                'currency': 'NGN',
                'max_occupancy': '3',
                'adult_capacity': '2',
                'children_capacity': '1',
                'bed_type': 'queen',
                'number_of_beds': '1',
                'room_size': '32',
                'bathroom_configuration': 'ensuite',
                'smoking_policy': 'non_smoking',
                'view_type': 'city',
                'additional_guest_charge': '5000',
                'extra_bed_available': 'on',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(RoomType.objects.filter(property=self.property, code='DLX').exists())

    def test_room_type_editing(self):
        response = self.client.post(
            reverse('room_type_update', args=[self.room_type.pk]),
            {
                'property': self.property.pk,
                'name': 'Standard Updated',
                'code': 'STD',
                'short_description': 'Updated description',
                'description': '',
                'base_rate': '35000',
                'currency': 'NGN',
                'max_occupancy': '2',
                'adult_capacity': '2',
                'children_capacity': '0',
                'bed_type': 'double',
                'number_of_beds': '1',
                'bathroom_configuration': 'ensuite',
                'smoking_policy': 'non_smoking',
                'view_type': 'city',
                'additional_guest_charge': '0',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.room_type.refresh_from_db()
        self.assertEqual(self.room_type.name, 'Standard Updated')
        self.assertEqual(self.room_type.base_rate, Decimal('35000.00'))

    def test_floor_creation_and_editing(self):
        response = self.client.post(
            reverse('floor_create'),
            {
                'property': self.property.pk,
                'name': 'Second Floor',
                'code': 'F2',
                'number': '2',
                'description': 'Second floor',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        floor = Floor.objects.get(property=self.property, code='F2')
        response = self.client.post(
            reverse('floor_update', args=[floor.pk]),
            {
                'property': self.property.pk,
                'name': 'Second Floor Updated',
                'code': 'F2',
                'number': '2',
                'description': 'Updated',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        floor.refresh_from_db()
        self.assertEqual(floor.name, 'Second Floor Updated')

    def test_individual_room_creation(self):
        response = self.client.post(
            reverse('room_create'),
            {
                'property': self.property.pk,
                'number': '102',
                'name': 'Garden Room',
                'room_type': self.room_type.pk,
                'floor': self.floor.pk,
                'description': 'Room description',
                'currency': 'NGN',
                'status': 'available',
                'housekeeping_status': 'clean',
                'maintenance_status': 'operational',
                'smoking_policy': 'non_smoking',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        room = Room.objects.get(property=self.property, number='102')
        self.assertEqual(room.floor, self.floor)
        self.assertEqual(room.room_type, self.room_type)

    def test_bulk_room_creation(self):
        created = bulk_create_rooms(
            property_obj=self.property,
            floor=self.floor,
            room_type=self.room_type,
            numbers=['110', '111', '112'],
            actor=self.manager,
        )
        self.assertEqual(len(created), 3)
        self.assertEqual(
            set(Room.objects.filter(property=self.property).values_list('number', flat=True)),
            {'101', '110', '111', '112'},
        )

    def test_duplicate_room_number_is_prevented(self):
        with self.assertRaises(RoomConfigurationError):
            bulk_create_rooms(
                property_obj=self.property,
                floor=self.floor,
                room_type=self.room_type,
                numbers=['101'],
                actor=self.manager,
            )

    def test_duplicate_floor_number_and_code_are_prevented(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Floor.objects.create(
                    property=self.property,
                    name='Duplicate',
                    code='F1',
                    number=1,
                )

    def test_duplicate_room_type_code_is_prevented(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RoomType.objects.create(
                    property=self.property,
                    name='Duplicate',
                    code='STD',
                )

    def test_property_relationships_are_validated(self):
        form = RoomForm(
            data={
                'property': self.property.pk,
                'number': '999',
                'room_type': self.room_type.pk,
                'floor': Floor.objects.create(
                    property=self.other_property,
                    name='Other floor',
                    code='O1',
                    number=1,
                ).pk,
                'status': 'available',
                'housekeeping_status': 'clean',
                'maintenance_status': 'operational',
                'is_active': 'on',
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('floor', form.errors)

    def test_room_rate_inheritance_and_override(self):
        self.assertEqual(self.room.effective_rate, Decimal('30000.00'))
        self.room.rate_override = Decimal('27500.00')
        self.room.save(update_fields=['rate_override'])
        self.assertEqual(self.room.effective_rate, Decimal('27500.00'))

    def test_historical_booking_price_is_not_changed_by_room_type_rate(self):
        guest = Guest.objects.create(first_name='Ada', last_name='Lovelace', phone='123')
        start = timezone.localdate() + timedelta(days=1)
        booking = Booking.objects.create(
            guest=guest,
            room=self.room,
            check_in=start,
            check_out=start + timedelta(days=2),
            nightly_rate=self.room.effective_rate,
            status='confirmed',
            created_by=self.manager,
        )
        self.room_type.base_rate = Decimal('40000.00')
        self.room_type.save(update_fields=['base_rate'])
        booking.refresh_from_db()
        self.assertEqual(booking.nightly_rate, Decimal('30000.00'))

    def test_active_reservation_protects_room_reassignment_and_deactivation(self):
        guest = Guest.objects.create(first_name='Grace', last_name='Hopper', phone='456')
        start = timezone.localdate()
        Booking.objects.create(
            guest=guest,
            room=self.room,
            check_in=start,
            check_out=start + timedelta(days=2),
            nightly_rate=Decimal('30000.00'),
            status='confirmed',
            created_by=self.manager,
        )
        with self.assertRaises(RoomConfigurationError):
            validate_room_configuration_change(
                self.room,
                floor_id=Floor.objects.create(
                    property=self.property,
                    name='Other',
                    code='O2',
                    number=2,
                ).pk,
            )
        with self.assertRaises(RoomConfigurationError):
            validate_room_configuration_change(self.room, is_active=False)

    def test_role_based_room_configuration_permissions(self):
        self.client.force_login(self.receptionist)
        response = self.client.get(reverse('room_type_create'))
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse('room_list'))
        self.assertEqual(response.status_code, 200)

    def test_room_listing_and_filters(self):
        response = self.client.get(
            reverse('room_list'),
            {
                'q': '101',
                'property': self.property.pk,
                'room_type': self.room_type.pk,
                'floor': self.floor.pk,
                'occupancy': 'available',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '101')

    def test_bulk_form_generates_preview_numbers(self):
        form = BulkRoomCreateForm(
            data={
                'property': self.property.pk,
                'floor': self.floor.pk,
                'room_type': self.room_type.pk,
                'starting_number': '101',
                'ending_number': '105',
                'number_pattern': '###',
            }
        )
        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.generated_numbers(),
            ['101', '102', '103', '104', '105'],
        )

    def test_room_type_delete_is_protected_when_rooms_exist(self):
        with self.assertRaises(ProtectedError):
            self.room_type.delete()
