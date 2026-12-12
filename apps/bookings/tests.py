from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import (
    Department,
    Employee,
    JobPosition,
    Permission,
    PropertyAccess,
    Role,
    User,
)
from apps.properties.models import Property
from apps.rooms.models import Floor, Room, RoomType

from .models import (
    Booking,
    CorporateCustomer,
    CorporateRate,
    Guest,
    GroupBooking,
    PaymentMethod,
    ReservationPolicy,
)
from .services import (
    ReservationError,
    cancel_booking,
    create_booking,
    create_group_booking,
    mark_no_show,
    issue_corporate_invoice,
    record_booking_payment,
    process_booking_refund,
    validate_room_availability,
)


class ReservationManagementTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username='reservation-manager',
            password='test-password',
            role='manager',
        )
        self.property = Property.objects.create(
            name='Main Hotel',
            currency='NGN',
        )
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
            max_occupancy=3,
            adult_capacity=2,
            children_capacity=1,
            additional_guest_charge=Decimal('2500.00'),
        )
        self.room = self._room('101')
        self.second_room = self._room('102')
        self.guest = Guest.objects.create(
            first_name='Ada',
            last_name='Lovelace',
            phone='08000000000',
            email='ada@example.com',
        )
        self.payment_method = PaymentMethod.objects.create(
            property=self.property,
            code='cash',
            name='Cash',
            is_default=True,
        )
        self.today = timezone.localdate()
        self.client.force_login(self.manager)

    def _room(self, number, room_type=None):
        return Room.objects.create(
            property=self.property,
            number=number,
            room_type=room_type or self.room_type,
            floor=self.floor,
            status='available',
            housekeeping_status='clean',
        )

    def _booking(self, room=None, start=None, end=None, status='confirmed'):
        start = start or self.today + timedelta(days=3)
        end = end or start + timedelta(days=2)
        return Booking.objects.create(
            guest=self.guest,
            room=room or self.room,
            property=self.property,
            room_type=self.room_type,
            check_in=start,
            check_out=end,
            nightly_rate=self.room_type.base_rate,
            status=status,
            created_by=self.manager,
        )

    def _create_post_data(self, **overrides):
        start = self.today + timedelta(days=8)
        data = {
            'property': self.property.pk,
            'first_name': 'Grace',
            'last_name': 'Hopper',
            'email': 'grace@example.com',
            'phone': '08011111111',
            'alternative_phone': '',
            'nationality': '',
            'id_type': '',
            'id_number': '',
            'address': '',
            'special_requests': '',
            'check_in': start.isoformat(),
            'check_out': (start + timedelta(days=2)).isoformat(),
            'room_type': self.room_type.pk,
            'floor': self.floor.pk,
            'room': self.room.pk,
            'adults': '1',
            'children': '0',
            'status': 'confirmed',
            'source': 'direct',
            'channel': 'front_desk',
            'reservation_type': 'individual',
            'corporate_customer': '',
            'discount_amount': '0',
            'notes': '',
            'payment_amount': '',
            'payment_method': '',
            'payment_reference': '',
        }
        data.update(overrides)
        return data

    def test_dashboard_and_calendar_render_with_live_data(self):
        self._booking(
            start=self.today,
            end=self.today + timedelta(days=1),
            status='confirmed',
        )
        response = self.client.get(reverse('booking_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['summary']['arrivals'], 1)
        self.assertEqual(response.context['summary']['total'], 1)
        calendar_response = self.client.get(
            reverse('booking_calendar'),
            {'view': 'week', 'property': self.property.pk},
        )
        self.assertEqual(calendar_response.status_code, 200)
        self.assertTrue(calendar_response.context['calendar_rows'])

    def test_list_search_and_status_filter(self):
        booking = self._booking()
        response = self.client.get(
            reverse('booking_list'),
            {'q': booking.reference, 'status': 'confirmed'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['bookings']), [booking])
        self.assertEqual(
            self.client.get(reverse('booking_list'), {'q': 'not-found'})
            .context['bookings'].count(),
            0,
        )

    def test_reservation_create_creates_guest_and_price_snapshot(self):
        response = self.client.post(
            reverse('booking_create'),
            self._create_post_data(),
        )
        self.assertEqual(response.status_code, 302)
        booking = Booking.objects.get(guest__email='grace@example.com')
        self.assertEqual(booking.property, self.property)
        self.assertEqual(booking.room, self.room)
        self.assertEqual(booking.room_subtotal, Decimal('60000.00'))
        self.assertEqual(booking.total_amount, Decimal('60000.00'))
        self.room_type.base_rate = Decimal('45000.00')
        self.room_type.save(update_fields=['base_rate'])
        booking.refresh_from_db()
        self.assertEqual(booking.nightly_rate, Decimal('30000.00'))
        self.assertEqual(booking.total_amount, Decimal('60000.00'))

    def test_existing_guest_is_reused_and_checkout_day_is_exclusive(self):
        self._booking(
            start=self.today + timedelta(days=3),
            end=self.today + timedelta(days=5),
            status='confirmed',
        )
        validate_room_availability(
            self.room,
            self.today + timedelta(days=5),
            self.today + timedelta(days=7),
        )
        guest_booking = self._booking(
            room=self.second_room,
            start=self.today + timedelta(days=1),
            end=self.today + timedelta(days=2),
            status='checked_out',
        )
        data = self._create_post_data(
            existing_guest=guest_booking.guest.pk,
            first_name='',
            last_name='',
            phone='',
            check_in=(self.today + timedelta(days=10)).isoformat(),
            check_out=(self.today + timedelta(days=12)).isoformat(),
        )
        response = self.client.post(reverse('booking_create'), data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Guest.objects.filter(email=self.guest.email).count(), 1)

    def test_double_booking_and_capacity_are_rejected(self):
        booking = self._booking()
        with self.assertRaisesRegex(ValueError, 'already booked'):
            validate_room_availability(
                self.room,
                booking.check_in + timedelta(days=1),
                booking.check_out + timedelta(days=1),
            )
        with self.assertRaisesRegex(ReservationError, 'Adult count'):
            create_booking(
                guest=self.guest,
                room_id=self.second_room.pk,
                check_in=self.today + timedelta(days=10),
                check_out=self.today + timedelta(days=11),
                adults=3,
                children=0,
                actor=self.manager,
            )

    def test_waitlist_has_no_room_and_does_not_consume_inventory(self):
        booking = create_booking(
            guest=self.guest,
            property_obj=self.property,
            room_type_id=self.room_type.pk,
            check_in=self.today + timedelta(days=3),
            check_out=self.today + timedelta(days=5),
            adults=1,
            children=0,
            actor=self.manager,
            status='waitlisted',
        )
        self.assertIsNone(booking.room_id)
        self.assertEqual(booking.room_type_id, self.room_type.pk)
        self.assertFalse(Booking.objects.filter(
            room=self.room, status__in=('pending', 'confirmed', 'checked_in')
        ).exists())

    def test_confirmed_reservation_does_not_check_guest_in(self):
        booking = create_booking(
            guest=self.guest,
            room_id=self.room.pk,
            check_in=self.today + timedelta(days=4),
            check_out=self.today + timedelta(days=6),
            adults=1,
            children=0,
            actor=self.manager,
            status='confirmed',
        )
        self.room.refresh_from_db()
        self.assertEqual(booking.status, 'confirmed')
        self.assertNotEqual(self.room.status, 'occupied')

    def test_cancellation_and_manual_no_show_are_audited(self):
        booking = self._booking()
        cancel_booking(
            booking.pk,
            actor=self.manager,
            reason='Guest changed plans',
            cancellation_fee=Decimal('1000.00'),
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'cancelled')
        self.assertEqual(booking.cancellation_reason, 'Guest changed plans')

        due_booking = self._booking(
            room=self.second_room,
            start=self.today,
            end=self.today + timedelta(days=1),
        )
        ReservationPolicy.objects.create(
            property=self.property,
            arrival_grace_hours=0,
        )
        mark_no_show(due_booking.pk, actor=self.manager)
        due_booking.refresh_from_db()
        self.assertEqual(due_booking.status, 'no_show')

    def test_no_show_cannot_be_processed_before_arrival(self):
        booking = self._booking()
        with self.assertRaisesRegex(ReservationError, 'arrival date'):
            mark_no_show(booking.pk, actor=self.manager)

    def test_no_show_respects_property_arrival_grace_period(self):
        booking = self._booking(start=self.today, end=self.today + timedelta(days=1))
        ReservationPolicy.objects.create(
            property=self.property,
            arrival_grace_hours=24,
        )
        with self.assertRaisesRegex(ReservationError, 'cannot be marked no-show until'):
            mark_no_show(booking.pk, actor=self.manager)

    def test_payment_is_recorded_in_folio_and_rejects_method_only(self):
        booking = self._booking()
        entry = record_booking_payment(
            booking.pk,
            actor=self.manager,
            amount=Decimal('10000.00'),
            method='cash',
            reference='RCPT-100',
        )
        booking.refresh_from_db()
        self.assertEqual(entry.entry_type, 'payment')
        self.assertEqual(booking.amount_paid, Decimal('10000.00'))
        with self.assertRaisesRegex(ReservationError, 'exceeds'):
            record_booking_payment(
                booking.pk,
                actor=self.manager,
                amount=Decimal('99999.00'),
                method='cash',
            )

    def test_group_booking_creates_separate_allocations_atomically(self):
        group, allocations = create_group_booking(
            property_obj=self.property,
            name='Engineering Summit',
            organization='Example Co',
            contact_name='Grace Hopper',
            contact_phone='08022222222',
            contact_email='grace@example.com',
            arrival_date=self.today + timedelta(days=12),
            departure_date=self.today + timedelta(days=14),
            room_ids=[self.room.pk, self.second_room.pk],
            actor=self.manager,
        )
        self.assertEqual(GroupBooking.objects.count(), 1)
        self.assertEqual(group.room_count, 2)
        self.assertEqual(len(allocations), 2)
        self.assertTrue(all(b.group_booking_id == group.pk for b in allocations))

    def test_group_booking_uses_separate_guests_and_applies_deposit_discount(self):
        group, allocations = create_group_booking(
            property_obj=self.property,
            name='Engineering Summit',
            organization='Example Co',
            contact_name='Grace Hopper',
            contact_phone='08022222222',
            contact_email='grace@example.com',
            arrival_date=self.today + timedelta(days=12),
            departure_date=self.today + timedelta(days=14),
            room_ids=[self.room.pk, self.second_room.pk],
            actor=self.manager,
            deposit_amount=Decimal('10000.00'),
            discount_amount=Decimal('6000.00'),
            deposit_method='cash',
            allocation_guests={
                self.room.pk: {
                    'first_name': 'Ada',
                    'last_name': 'Lovelace',
                    'phone': '08033333333',
                    'email': 'ada@example.com',
                },
                self.second_room.pk: {
                    'first_name': 'Grace',
                    'last_name': 'Hopper',
                    'phone': '08044444444',
                    'email': 'grace@example.com',
                },
            },
        )
        self.assertEqual(group.discount_amount, Decimal('6000.00'))
        self.assertEqual(group.deposit_amount, Decimal('10000.00'))
        self.assertEqual(
            {allocation.guest.first_name for allocation in allocations},
            {'Ada', 'Grace'},
        )
        for allocation in allocations:
            allocation.refresh_from_db(fields=['amount_paid'])
        self.assertEqual(
            sum((allocation.amount_paid for allocation in allocations), Decimal('0')),
            Decimal('10000.00'),
        )

    def test_corporate_invoice_and_refund_are_processed(self):
        customer = CorporateCustomer.objects.create(
            property=self.property,
            company_name='Example Corporation',
            credit_limit=Decimal('100000.00'),
            direct_billing_enabled=True,
        )
        booking = create_booking(
            guest=self.guest,
            room_id=self.room.pk,
            check_in=self.today + timedelta(days=20),
            check_out=self.today + timedelta(days=22),
            adults=1,
            children=0,
            actor=self.manager,
            corporate_customer=customer,
            billing_to_corporate=True,
        )
        invoice = issue_corporate_invoice(booking.pk, actor=self.manager)
        self.assertEqual(invoice.status, 'issued')
        self.assertEqual(invoice.amount, booking.total_amount)

        booking.amount_paid = Decimal('10000.00')
        booking.refund_status = 'pending'
        booking.refund_amount = Decimal('5000.00')
        booking.save(update_fields=['amount_paid', 'refund_status', 'refund_amount'])
        entry = process_booking_refund(
            booking.pk,
            actor=self.manager,
            amount=Decimal('5000.00'),
            method='cash',
            reference='REFUND-1',
        )
        booking.refresh_from_db()
        self.assertEqual(entry.entry_type, 'refund')
        self.assertEqual(booking.refund_status, 'processed')

    def test_payment_method_configuration_and_corporate_invoice_routes(self):
        response = self.client.get(
            reverse('payment_method_manage'),
            {'property': self.property.pk},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse('payment_method_manage'),
            {
                'property': self.property.pk,
                'code': 'bank_card',
                'name': 'Bank card',
                'is_active': 'on',
                'is_default': '',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(PaymentMethod.objects.filter(
            property=self.property,
            code='bank_card',
        ).exists())

        customer = CorporateCustomer.objects.create(
            property=self.property,
            company_name='Invoice Company',
            credit_limit=Decimal('100000.00'),
            direct_billing_enabled=True,
        )
        booking = create_booking(
            guest=self.guest,
            room_id=self.room.pk,
            check_in=self.today + timedelta(days=20),
            check_out=self.today + timedelta(days=22),
            adults=1,
            children=0,
            actor=self.manager,
            corporate_customer=customer,
            billing_to_corporate=True,
        )
        response = self.client.get(reverse('booking_detail', args=[booking.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse('corporate_invoice_issue', args=[booking.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(hasattr(booking, 'corporate_invoice'))

    def test_group_create_form_accepts_per_room_guest_details(self):
        response = self.client.post(
            reverse('group_booking_create'),
            {
                'property': self.property.pk,
                'name': 'Conference',
                'organization': 'Example Co',
                'contact_name': 'Grace Hopper',
                'contact_phone': '08000000001',
                'contact_email': 'grace@example.com',
                'arrival_date': (self.today + timedelta(days=30)).isoformat(),
                'departure_date': (self.today + timedelta(days=32)).isoformat(),
                'rooms': [self.room.pk, self.second_room.pk],
                'deposit_amount': '0',
                'discount_amount': '0',
                'deposit_method': '',
                'deposit_reference': '',
                'notes': '',
                f'guest_{self.room.pk}_first_name': 'Ada',
                f'guest_{self.room.pk}_last_name': 'Lovelace',
                f'guest_{self.room.pk}_phone': '08000000002',
                f'guest_{self.room.pk}_email': 'ada@example.com',
                f'guest_{self.second_room.pk}_first_name': 'Grace',
                f'guest_{self.second_room.pk}_last_name': 'Hopper',
                f'guest_{self.second_room.pk}_phone': '08000000003',
                f'guest_{self.second_room.pk}_email': 'grace@example.com',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            set(GroupBooking.objects.get(name='Conference').allocations.values_list(
                'guest__first_name', flat=True
            )),
            {'Ada', 'Grace'},
        )

    def test_corporate_rate_is_snapshotted(self):
        customer = CorporateCustomer.objects.create(
            property=self.property,
            company_name='Example Ltd',
            credit_limit=Decimal('100000.00'),
        )
        CorporateRate.objects.create(
            customer=customer,
            room_type=self.room_type,
            nightly_rate=Decimal('22000.00'),
            starts_on=self.today,
        )
        booking = create_booking(
            guest=self.guest,
            room_id=self.room.pk,
            check_in=self.today + timedelta(days=15),
            check_out=self.today + timedelta(days=17),
            adults=1,
            children=0,
            actor=self.manager,
            corporate_customer=customer,
        )
        self.assertEqual(booking.nightly_rate, Decimal('22000.00'))
        customer.contracted_rates.update(nightly_rate=Decimal('25000.00'))
        booking.refresh_from_db()
        self.assertEqual(booking.nightly_rate, Decimal('22000.00'))

    def test_unprivileged_user_cannot_create_or_read_reservations(self):
        staff = User.objects.create_user(
            username='reservation-staff',
            password='test-password',
            role='staff',
        )
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse('booking_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('booking_list')).status_code, 403)

    def test_reservation_property_scope_is_enforced(self):
        department = Department.objects.create(
            property=self.property,
            name='Front Office',
            code='FO',
        )
        position = JobPosition.objects.create(
            department=department,
            name='Receptionist',
            code='REC',
        )
        receptionist = User.objects.create_user(
            username='scoped-receptionist',
            password='test-password',
            role='receptionist',
        )
        employee = Employee.objects.create(
            user=receptionist,
            employee_id='EMP-RES-1',
            department=department,
            position=position,
            property=self.property,
            start_date=self.today,
            created_by=self.manager,
        )
        PropertyAccess.objects.create(employee=employee, property=self.property)
        permission, _ = Permission.objects.get_or_create(
            code='reservations.view',
            defaults={'module': 'reservations', 'name': 'View reservations'},
        )
        guest_permission, _ = Permission.objects.get_or_create(
            code='reservations.view_guests',
            defaults={'module': 'reservations', 'name': 'View guest information'},
        )
        role = Role.objects.create(
            property=self.property,
            name='Reservation viewer',
            code='reservation-viewer',
            created_by=self.manager,
        )
        role.permissions.add(permission, guest_permission)
        receptionist.custom_roles.add(role)
        booking = self._booking()
        self.client.force_login(receptionist)
        response = self.client.get(reverse('booking_detail', args=[booking.pk]))
        self.assertEqual(response.status_code, 200)

        other_property = Property.objects.create(name='Other property')
        other_floor = Floor.objects.create(
            property=other_property, name='Ground', code='G', number=0
        )
        other_type = RoomType.objects.create(
            property=other_property, name='Standard', code='STD'
        )
        other_room = Room.objects.create(
            property=other_property,
            number='001',
            floor=other_floor,
            room_type=other_type,
        )
        other_booking = Booking.objects.create(
            guest=self.guest,
            room=other_room,
            property=other_property,
            room_type=other_type,
            check_in=self.today + timedelta(days=20),
            check_out=self.today + timedelta(days=21),
            nightly_rate=other_type.base_rate,
            created_by=self.manager,
        )
        self.assertEqual(
            self.client.get(reverse('booking_detail', args=[other_booking.pk])).status_code,
            404,
        )
