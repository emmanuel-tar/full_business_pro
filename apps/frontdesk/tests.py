from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.bookings.models import Booking, Guest
from apps.bookings.services import validate_room_availability
from apps.frontdesk.models import GuestFolio, HousekeepingTask
from apps.frontdesk.services import RoomOperationError, check_out_booking, extend_stay
from apps.properties.models import Property
from apps.rooms.models import Floor, MaintenanceIssue, Room, RoomType


class RoomRackTestCase(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username='manager', password='test-password', role='manager'
        )
        self.receptionist = User.objects.create_user(
            username='receptionist', password='test-password', role='receptionist'
        )
        self.housekeeper = User.objects.create_user(
            username='housekeeper', password='test-password', role='housekeeping'
        )
        self.supervisor = User.objects.create_user(
            username='supervisor',
            password='test-password',
            role='housekeeping_supervisor',
        )
        self.maintenance = User.objects.create_user(
            username='maintenance', password='test-password', role='maintenance'
        )
        self.staff = User.objects.create_user(
            username='staff', password='test-password', role='staff'
        )
        self.property = Property.objects.create(name='Test Hotel')
        self.floor_one = Floor.objects.create(
            property=self.property,
            name='First Floor',
            code='F1',
            number=1,
        )
        self.floor_two = Floor.objects.create(
            property=self.property,
            name='Second Floor',
            code='F2',
            number=2,
        )
        self.floor_three = Floor.objects.create(
            property=self.property,
            name='Third Floor',
            code='F3',
            number=3,
        )
        self.standard_type = RoomType.objects.create(
            property=self.property,
            name='Standard',
            code='STD',
            base_rate=Decimal('25000.00'),
            max_occupancy=2,
        )
        self.suite_type = RoomType.objects.create(
            property=self.property,
            name='Suite',
            code='STE',
            base_rate=Decimal('50000.00'),
            max_occupancy=4,
        )
        self.available_room = Room.objects.create(
            number='101',
            property=self.property,
            room_type=self.standard_type,
            floor=self.floor_one,
            status='available',
            housekeeping_status='clean',
        )
        self.occupied_room = Room.objects.create(
            number='102',
            property=self.property,
            room_type=self.standard_type,
            floor=self.floor_one,
            status='occupied',
            housekeeping_status='clean',
        )
        self.reserved_room = Room.objects.create(
            number='201',
            property=self.property,
            room_type=self.suite_type,
            floor=self.floor_two,
            status='reserved',
            housekeeping_status='clean',
        )
        self.dirty_room = Room.objects.create(
            number='202',
            property=self.property,
            room_type=self.suite_type,
            floor=self.floor_two,
            status='available',
            housekeeping_status='dirty',
        )
        self.out_of_order_room = Room.objects.create(
            number='301',
            property=self.property,
            room_type=self.standard_type,
            floor=self.floor_three,
            status='out_of_order',
            housekeeping_status='clean',
        )
        self.client.force_login(self.manager)

    def _room_ids(self, response):
        return {
            room.pk
            for group in response.context['room_groups']
            for room in group['rooms']
        }

    def _booking(self, room, start, end, status='confirmed'):
        guest = Guest.objects.create(
            first_name='Ada',
            last_name='Lovelace',
            phone='08000000000',
        )
        return Booking.objects.create(
            guest=guest,
            room=room,
            check_in=start,
            check_out=end,
            nightly_rate=room.room_type.base_rate,
            status=status,
            created_by=self.manager,
        )

    def test_room_rack_loads_successfully(self):
        response = self.client.get(reverse('room_rack'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'frontdesk/room_rack.html')

    def test_room_summary_figures_are_correct(self):
        HousekeepingTask.objects.create(
            room=self.dirty_room,
            status='completed',
            notes='Awaiting inspection',
        )
        response = self.client.get(reverse('room_rack'))
        summary = response.context['summary']
        self.assertEqual(summary['total'], 5)
        self.assertEqual(summary['available'], 2)
        self.assertEqual(summary['occupied'], 1)
        self.assertEqual(summary['reserved'], 1)
        self.assertEqual(summary['dirty'], 1)
        self.assertEqual(summary['awaiting_inspection'], 1)
        self.assertEqual(summary['out_of_order'], 1)

    def test_room_search_by_number_and_guest(self):
        booking = self._booking(
            self.occupied_room,
            timezone.localdate() - timedelta(days=1),
            timezone.localdate() + timedelta(days=2),
            status='checked_in',
        )
        response = self.client.get(reverse('room_rack'), {'q': '102'})
        self.assertEqual(self._room_ids(response), {self.occupied_room.pk})
        response = self.client.get(reverse('room_rack'), {'q': booking.guest.last_name})
        self.assertEqual(self._room_ids(response), {self.occupied_room.pk})

    def test_room_filters_work_together(self):
        response = self.client.get(
            reverse('room_rack'),
            {
                'floor': '2',
                'category': self.suite_type.pk,
                'housekeeping': 'dirty',
                'occupancy': 'available',
            },
        )
        self.assertEqual(self._room_ids(response), {self.dirty_room.pk})

    def test_room_details_display_current_guest_and_history(self):
        booking = self._booking(
            self.occupied_room,
            timezone.localdate() - timedelta(days=1),
            timezone.localdate() + timedelta(days=2),
            status='checked_in',
        )
        response = self.client.get(reverse('rack_room_detail', args=[self.occupied_room.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.occupied_room.number)
        self.assertContains(response, booking.guest.first_name)
        self.assertContains(response, booking.reference)
        self.assertTemplateUsed(response, 'frontdesk/room_detail.html')

    def test_room_details_partial_is_available_for_rack_drawer(self):
        response = self.client.get(
            reverse('rack_room_detail', args=[self.occupied_room.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'frontdesk/_room_detail.html')

    def test_unauthorized_employee_cannot_modify_room(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse('mark_room_dirty', args=[self.available_room.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_occupied_room_cannot_be_assigned_to_another_guest(self):
        start = timezone.localdate()
        end = start + timedelta(days=2)
        with self.assertRaisesRegex(ValueError, 'currently occupied'):
            validate_room_availability(self.occupied_room, start, end)

    def test_overlapping_confirmed_bookings_are_prevented(self):
        start = timezone.localdate() + timedelta(days=5)
        end = start + timedelta(days=3)
        self._booking(self.available_room, start, end)
        with self.assertRaisesRegex(ValueError, 'already booked'):
            validate_room_availability(
                self.available_room,
                start + timedelta(days=1),
                end + timedelta(days=1),
            )

    def test_checkout_marks_room_dirty_and_creates_housekeeping_task(self):
        booking = self._booking(
            self.occupied_room,
            timezone.localdate() - timedelta(days=1),
            timezone.localdate() + timedelta(days=2),
            status='checked_in',
        )
        GuestFolio.objects.create(booking=booking)
        check_out_booking(booking.pk, self.receptionist)
        self.occupied_room.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'checked_out')
        self.assertEqual(self.occupied_room.housekeeping_status, 'dirty')
        self.assertTrue(HousekeepingTask.objects.filter(booking=booking).exists())

    def test_housekeeping_staff_can_update_cleaning_status(self):
        task = HousekeepingTask.objects.create(
            room=self.dirty_room,
            status='pending',
            notes='Checkout cleaning',
        )
        self.client.force_login(self.housekeeper)
        response = self.client.post(
            reverse('housekeeping_action', args=[task.pk, 'accept'])
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse('housekeeping_action', args=[task.pk, 'start'])
        )
        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.dirty_room.refresh_from_db()
        self.assertEqual(task.status, 'in_progress')
        self.assertEqual(task.assigned_to, self.housekeeper)
        self.assertEqual(self.dirty_room.housekeeping_status, 'cleaning')

    def test_out_of_order_room_cannot_be_reserved(self):
        start = timezone.localdate() + timedelta(days=1)
        with self.assertRaisesRegex(ValueError, 'out of order'):
            validate_room_availability(
                self.out_of_order_room,
                start,
                start + timedelta(days=2),
            )

    def test_stay_extension_checks_availability(self):
        start = timezone.localdate()
        booking = self._booking(
            self.occupied_room,
            start,
            start + timedelta(days=3),
            status='checked_in',
        )
        self._booking(
            self.occupied_room,
            start + timedelta(days=4),
            start + timedelta(days=6),
        )
        with self.assertRaisesRegex(ValueError, 'already booked'):
            extend_stay(booking.pk, start + timedelta(days=5), self.receptionist)

    def test_stay_extension_updates_price_snapshot(self):
        start = timezone.localdate()
        booking = self._booking(
            self.occupied_room,
            start,
            start + timedelta(days=2),
            status='checked_in',
        )
        original_total = booking.total_amount
        extend_stay(booking.pk, start + timedelta(days=4), self.receptionist)
        booking.refresh_from_db()
        self.assertEqual(booking.room_subtotal, Decimal('100000.00'))
        self.assertEqual(booking.total_amount, original_total + Decimal('50000.00'))
        self.assertEqual(booking.nights, 4)

    def test_checkout_day_can_be_next_guest_checkin_day(self):
        start = timezone.localdate() + timedelta(days=2)
        end = start + timedelta(days=3)
        self._booking(self.available_room, start, end)
        validate_room_availability(
            self.available_room,
            end,
            end + timedelta(days=2),
        )

    def test_maintenance_issue_can_be_assigned_and_updated(self):
        self.client.force_login(self.maintenance)
        response = self.client.post(
            reverse('maintenance_issue_create', args=[self.available_room.pk]),
            {
                'title': 'Air conditioner fault',
                'description': 'The unit does not cool the room.',
                'assigned_to': self.maintenance.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        issue = MaintenanceIssue.objects.get(room=self.available_room)
        response = self.client.post(
            reverse(
                'maintenance_issue_update',
                args=[self.available_room.pk, issue.pk],
            ),
            {
                'status': 'in_progress',
                'assigned_to': self.maintenance.pk,
                'resolution_notes': 'Technician has started diagnosis.',
            },
        )
        self.assertEqual(response.status_code, 200)
        issue.refresh_from_db()
        self.assertEqual(issue.status, 'in_progress')
        self.assertEqual(issue.assigned_to, self.maintenance)
        self.assertIsNotNone(issue.started_at)
