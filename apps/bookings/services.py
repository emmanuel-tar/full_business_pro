from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, time, timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.services import record_audit
from apps.frontdesk.models import FolioEntry, GuestFolio
from apps.rooms.models import MaintenanceIssue, Room, RoomType

from .models import (
    Booking,
    CorporateCustomer,
    CorporateRate,
    CorporateInvoice,
    GroupBooking,
    Guest,
    PaymentMethod,
    ReservationPolicy,
)


ACTIVE_BOOKING_STATUSES = ('pending', 'confirmed', 'checked_in')
CENT = Decimal('0.01')


class ReservationError(Exception):
    pass


def _money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _sync_room_occupancy(room, actor, notes):
    from apps.frontdesk.services import sync_room_occupancy
    sync_room_occupancy(room, actor, notes)


def overlapping_bookings(room, check_in, check_out, exclude_booking=None):
    statuses = ['confirmed', 'checked_in']
    policy = ReservationPolicy.objects.filter(property_id=room.property_id).first()
    if policy is None or policy.pending_holds_inventory:
        statuses.append('pending')
    queryset = Booking.objects.filter(
        room=room,
        status__in=statuses,
        check_in__lt=check_out,
        check_out__gt=check_in,
    )
    if exclude_booking is not None:
        queryset = queryset.exclude(pk=exclude_booking.pk)
    return queryset


def validate_room_availability(room, check_in, check_out, exclude_booking=None):
    if not check_in or not check_out or check_out <= check_in:
        raise ValueError('Check-out must be after check-in.')
    if not room.is_active:
        raise ValueError('This room is inactive.')
    if room.status == 'out_of_order' or room.maintenance_status != 'operational':
        raise ValueError('This room is out of order or under maintenance.')
    if MaintenanceIssue.objects.filter(
        room=room, status__in=('reported', 'assigned', 'in_progress')
    ).exists():
        raise ValueError('This room has an active maintenance issue.')
    today = timezone.localdate()
    is_own_current_stay = (
        exclude_booking is not None
        and exclude_booking.status == 'checked_in'
        and exclude_booking.room_id == room.pk
        and exclude_booking.check_in <= today < exclude_booking.check_out
    )
    if (
        room.status == 'occupied'
        and check_in <= today < check_out
        and not is_own_current_stay
    ):
        raise ValueError('This room is currently occupied.')
    if overlapping_bookings(room, check_in, check_out, exclude_booking).exists():
        raise ValueError('This room is already booked for the selected dates.')
    if not room.floor.is_active or not room.room_type.is_active:
        raise ValueError('The selected room, floor, or room type is inactive.')


def available_rooms(*, property_obj, check_in, check_out, room_type=None, floor=None,
                    adults=1, children=0):
    if not check_in or not check_out or check_out <= check_in:
        raise ValueError('Check-out must be after check-in.')
    if adults < 1 or children < 0:
        raise ValueError('Enter a valid guest count.')
    rooms = Room.objects.filter(
        property=property_obj,
        is_active=True,
        floor__is_active=True,
        room_type__is_active=True,
        maintenance_status='operational',
    ).exclude(status='out_of_order').exclude(
        maintenance_issues__status__in=('reported', 'assigned', 'in_progress')
    ).distinct().select_related('room_type', 'floor')
    if room_type:
        rooms = rooms.filter(room_type=room_type)
    if floor:
        rooms = rooms.filter(floor=floor)
    rooms = [
        room for room in rooms
        if adults + children <= room.effective_max_occupancy
        and adults <= room.room_type.adult_capacity
        and children <= room.room_type.children_capacity
        and not overlapping_bookings(room, check_in, check_out).exists()
        and not (
            room.status == 'occupied'
            and check_in <= timezone.localdate() < check_out
        )
    ]
    return rooms


def calculate_pricing(room, check_in, check_out, *, room_type=None, adults=1, children=0,
                      discount=Decimal('0'), corporate_customer=None,
                      agreed_rate=None):
    nights = (check_out - check_in).days
    room_type = room.room_type if room is not None else room_type
    if room_type is None:
        raise ReservationError('A room type is required to calculate reservation pricing.')
    base_rate = room.effective_rate if room is not None else room_type.base_rate
    rate = agreed_rate if agreed_rate is not None else base_rate
    room_subtotal = _money(rate * nights)
    extra_guests = max(0, adults + children - 2)
    extra_guest_charge = (
        room.effective_additional_guest_charge
        if room is not None else room_type.additional_guest_charge
    )
    additional_guest_amount = _money(
        extra_guest_charge * extra_guests * nights
    )
    discount = _money(discount)
    if discount < 0 or discount > room_subtotal + additional_guest_amount:
        raise ReservationError(
            'Discount cannot exceed the room and additional-guest charges.'
        )
    taxable_base = max(Decimal('0'), room_subtotal + additional_guest_amount - discount)
    policy, _ = ReservationPolicy.objects.get_or_create(
        property=room.property if room is not None else room_type.property,
        defaults={
            'tax_percent': Decimal('0.00'),
            'service_charge_percent': Decimal('0.00'),
        },
    )
    tax = _money(taxable_base * policy.tax_percent / Decimal('100'))
    service_charge = _money(
        taxable_base * policy.service_charge_percent / Decimal('100')
    )
    total = max(
        Decimal('0.00'),
        room_subtotal + additional_guest_amount + tax + service_charge - discount,
    )
    return {
        'nightly_rate': _money(rate),
        'room_subtotal': room_subtotal,
        'additional_guest_amount': additional_guest_amount,
        'extra_bed_amount': Decimal('0.00'),
        'tax_amount': tax,
        'service_charge_amount': service_charge,
        'discount_amount': _money(discount),
        'total_amount': _money(total),
        'currency': room.effective_currency if room is not None else room_type.currency,
    }


def _corporate_rate(customer, room, check_in):
    if customer is None:
        return None
    if customer.property_id != room.property_id or not customer.is_active:
        raise ReservationError('Select an active corporate customer for this property.')
    rate = CorporateRate.objects.filter(
        customer=customer,
        room_type=room.room_type,
        is_active=True,
        starts_on__lte=check_in,
    ).filter(
        models_q_ends_on(check_in)
    ).order_by('-starts_on').first()
    return rate.nightly_rate if rate else None


def models_q_ends_on(check_in):
    from django.db.models import Q
    return Q(ends_on__isnull=True) | Q(ends_on__gte=check_in)


def _audit_booking(actor, booking, action, previous=None, new=None, request=None,
                   notes=''):
    record_audit(
        actor,
        action,
        'reservations',
        affected_model='Booking',
        affected_id=booking.pk,
        previous=previous or {},
        new=new or {},
        request=request,
        notes=notes,
    )


@transaction.atomic
def create_booking(*, guest, room_id=None, property_obj=None, room_type_id=None,
                   check_in, check_out, adults, children,
                   actor, status='confirmed', source='direct',
                   channel='front_desk', reservation_type='individual',
                   notes='', discount=Decimal('0'), corporate_customer=None,
                   group_booking=None, request=None, agreed_rate=None,
                   billing_to_corporate=False):
    if status not in ('pending', 'confirmed', 'waitlisted'):
        raise ReservationError('A reservation must start as pending, confirmed, or waitlisted.')
    if adults < 1 or children < 0:
        raise ReservationError('Enter a valid guest count.')
    if check_out <= check_in:
        raise ReservationError('Check-out must be after check-in.')
    if discount < 0:
        raise ReservationError('Discount cannot be negative.')
    room = None
    if room_id is not None:
        room = Room.objects.select_for_update().select_related(
            'property', 'room_type', 'floor'
        ).get(pk=room_id)
        if status != 'waitlisted':
            validate_room_availability(room, check_in, check_out)
        elif not room.is_active or room.maintenance_status != 'operational':
            raise ReservationError('Waitlist room selection must be an active room.')
        elif MaintenanceIssue.objects.filter(
            room=room, status__in=('reported', 'assigned', 'in_progress')
        ).exists():
            raise ReservationError('Waitlist room selection has an active maintenance issue.')
        property_obj = room.property
        room_type = room.room_type
    else:
        if status != 'waitlisted':
            raise ReservationError('Select a room before confirming a reservation.')
        if property_obj is None:
            raise ReservationError('Select a property for the waitlist.')
        room_type = RoomType.objects.select_related('property').get(
            pk=room_type_id,
            property=property_obj,
            is_active=True,
        )
    max_occupancy = room.effective_max_occupancy if room else room_type.max_occupancy
    if adults + children > max_occupancy:
        raise ReservationError('Guest count exceeds the room capacity.')
    if adults > room_type.adult_capacity:
        raise ReservationError('Adult count exceeds this room type capacity.')
    if children > room_type.children_capacity:
        raise ReservationError('Child count exceeds this room type capacity.')
    if corporate_customer and agreed_rate is None and room is not None:
        agreed_rate = _corporate_rate(corporate_customer, room, check_in)
    if corporate_customer and corporate_customer.property_id != property_obj.pk:
        raise ReservationError('The corporate account belongs to another property.')
    pricing = calculate_pricing(
        room,
        check_in,
        check_out,
        room_type=room_type,
        adults=adults,
        children=children,
        discount=discount,
        corporate_customer=corporate_customer,
        agreed_rate=agreed_rate,
    )
    if billing_to_corporate:
        if corporate_customer is None or not corporate_customer.direct_billing_enabled:
            raise ReservationError(
                'Direct billing requires an enabled corporate account.'
            )
        outstanding = sum(
            (
                existing.balance
                for existing in corporate_customer.bookings.exclude(
                    status__in=('cancelled', 'no_show')
                )
            ),
            start=Decimal('0.00'),
        )
        if outstanding + pricing['total_amount'] > corporate_customer.credit_limit:
            raise ReservationError('This booking exceeds the corporate credit limit.')
    booking = Booking.objects.create(
        guest=guest,
        room=room,
        room_type=room_type,
        property=property_obj,
        group_booking=group_booking,
        corporate_customer=corporate_customer,
        billing_to_corporate=billing_to_corporate,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
        status=status,
        source=source,
        channel=channel,
        reservation_type=reservation_type,
        notes=notes,
        created_by=actor,
        **pricing,
    )
    if room is not None and status in ('pending', 'confirmed'):
        _sync_room_occupancy(room, actor, f'Reservation {booking.reference} created')
    _audit_booking(
        actor,
        booking,
        'Reservation created',
        new={
            'reference': booking.reference,
            'room': room.number if room else f'Waitlist: {room_type.name}',
            'dates': f'{check_in} to {check_out}',
            'status': status,
            'total': str(booking.total_amount),
        },
        request=request,
    )
    return booking


@transaction.atomic
def confirm_booking(booking_id, actor, request=None):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status != 'pending':
        raise ReservationError('Only pending reservations can be confirmed.')
    if booking.room_id is None:
        raise ReservationError('Assign an available room before confirming this reservation.')
    room = Room.objects.select_for_update().select_related(
        'property', 'room_type', 'floor'
    ).get(pk=booking.room_id)
    validate_room_availability(room, booking.check_in, booking.check_out, booking)
    booking.status = 'confirmed'
    booking.save(update_fields=['status'])
    _sync_room_occupancy(room, actor, f'Reservation {booking.reference} confirmed')
    _audit_booking(
        actor, booking, 'Reservation confirmed',
        previous={'status': 'pending'}, new={'status': 'confirmed'}, request=request,
    )
    return booking


@transaction.atomic
def update_booking(booking_id, *, actor, check_in=None, check_out=None, room_id=None,
                   room_type_id=None, status=None, guest=None, adults=None,
                   children=None, notes=None, discount=None, request=None,
                   billing_to_corporate=None):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status not in ('pending', 'confirmed', 'waitlisted'):
        raise ReservationError('Only pending, confirmed, or waitlisted reservations can be edited.')
    new_status = status or booking.status
    if new_status not in ('pending', 'confirmed', 'waitlisted'):
        raise ReservationError('This status transition is not allowed.')
    allowed_statuses = {
        'pending': ('pending', 'confirmed'),
        'confirmed': ('confirmed',),
        'waitlisted': ('waitlisted', 'confirmed'),
    }
    if new_status not in allowed_statuses[booking.status]:
        raise ReservationError('This reservation status transition is not allowed.')
    old_values = {
        'room': booking.room.number if booking.room_id else None,
        'check_in': str(booking.check_in),
        'check_out': str(booking.check_out),
    }
    old_room = booking.room
    new_room_id = room_id if room_id is not None else booking.room_id
    room = None
    if new_room_id:
        room = Room.objects.select_for_update().select_related(
            'property', 'room_type', 'floor'
        ).get(pk=new_room_id)
        if room.property_id != booking.property_id:
            raise ReservationError('A reservation cannot be moved to another property.')
    elif new_status != 'waitlisted':
        raise ReservationError('Assign an available room before confirming this reservation.')
    new_check_in = check_in or booking.check_in
    new_check_out = check_out or booking.check_out
    room_type = (
        room.room_type if room else
        RoomType.objects.get(pk=room_type_id or booking.room_type_id, property=booking.property)
    )
    if room and new_status != 'waitlisted':
        validate_room_availability(room, new_check_in, new_check_out, booking)
    new_adults = adults if adults is not None else booking.adults
    new_children = children if children is not None else booking.children
    max_occupancy = room.effective_max_occupancy if room else room_type.max_occupancy
    if new_adults < 1 or new_adults + new_children > max_occupancy:
        raise ReservationError('Guest count exceeds the selected room capacity.')
    if new_adults > room_type.adult_capacity or new_children > room_type.children_capacity:
        raise ReservationError('Guest count exceeds this room type capacity.')
    discount_amount = (
        booking.discount_amount if discount is None else _money(discount)
    )
    if discount_amount < 0:
        raise ReservationError('Discount cannot be negative.')
    pricing = calculate_pricing(
        room, new_check_in, new_check_out,
        room_type=room_type,
        adults=new_adults, children=new_children,
        discount=discount_amount,
        corporate_customer=booking.corporate_customer,
        agreed_rate=booking.nightly_rate,
    )
    booking.room = room
    booking.room_type = room_type
    booking.property = room.property if room else booking.property
    booking.status = new_status
    booking.check_in = new_check_in
    booking.check_out = new_check_out
    booking.adults = new_adults
    booking.children = new_children
    if guest is not None:
        booking.guest = guest
    if notes is not None:
        booking.notes = notes
    if billing_to_corporate is not None:
        if billing_to_corporate:
            if (
                booking.corporate_customer is None
                or not booking.corporate_customer.direct_billing_enabled
            ):
                raise ReservationError(
                    'Direct billing requires an enabled corporate account.'
                )
        booking.billing_to_corporate = billing_to_corporate
    for field, value in pricing.items():
        setattr(booking, field, value)
    booking.save()
    _audit_booking(
        actor,
        booking,
        'Reservation updated',
        previous=old_values,
        new={
            'room': room.number if room else f'Waitlist: {room_type.name}',
            'check_in': str(new_check_in),
            'check_out': str(new_check_out),
        },
        request=request,
    )
    if old_room is not None and old_room.pk != getattr(room, 'pk', None):
        _sync_room_occupancy(old_room, actor, f'Reservation {booking.reference} moved')
    if room is not None and booking.status in ('pending', 'confirmed'):
        _sync_room_occupancy(room, actor, f'Reservation {booking.reference} updated')
    return booking


@transaction.atomic
def cancel_booking(booking_id, *, actor, reason, cancellation_fee=None, request=None):
    booking = Booking.objects.select_for_update().select_related('room').get(pk=booking_id)
    if booking.status not in ('pending', 'confirmed'):
        raise ReservationError('Only pending or confirmed reservations can be cancelled.')
    if not reason.strip():
        raise ReservationError('A cancellation reason is required.')
    old_status = booking.status
    paid = max(booking.amount_paid, Decimal('0.00'))
    fee = _money(cancellation_fee or Decimal('0.00'))
    if fee < 0 or fee > booking.total_amount:
        raise ReservationError('Cancellation fee must be between zero and the reservation total.')
    booking.status = 'cancelled'
    booking.cancellation_reason = reason.strip()
    booking.cancellation_fee = fee
    booking.refund_amount = max(Decimal('0.00'), paid - fee)
    booking.deposit_retained = min(paid, fee)
    booking.refund_status = 'pending' if booking.refund_amount else 'not_required'
    booking.cancelled_by = actor
    booking.cancelled_at = timezone.now()
    booking.save(update_fields=[
        'status', 'cancellation_reason', 'cancellation_fee', 'refund_amount',
        'deposit_retained', 'refund_status', 'cancelled_by', 'cancelled_at',
    ])
    if booking.room_id:
        _sync_room_occupancy(booking.room, actor, f'Reservation {booking.reference} cancelled')
    _audit_booking(
        actor,
        booking,
        'Reservation cancelled',
        previous={'status': old_status},
        new={
            'status': 'cancelled',
            'fee': str(fee),
            'refund': str(booking.refund_amount),
        },
        request=request,
        notes=reason.strip(),
    )
    return booking


@transaction.atomic
def mark_no_show(booking_id, *, actor, fee=None, request=None):
    booking = Booking.objects.select_for_update().select_related(
        'room', 'property'
    ).get(pk=booking_id)
    if booking.status != 'confirmed':
        raise ReservationError('Only confirmed reservations can be marked no-show.')
    if booking.check_in > timezone.localdate():
        raise ReservationError('The arrival date has not been reached.')
    policy = ReservationPolicy.objects.filter(property=booking.property).first()
    grace_hours = policy.arrival_grace_hours if policy else 6
    grace_deadline = datetime.combine(
        booking.check_in,
        time.min,
        tzinfo=timezone.get_current_timezone(),
    ) + timedelta(hours=grace_hours)
    if timezone.now() < grace_deadline:
        raise ReservationError(
            f'This reservation cannot be marked no-show until '
            f'{timezone.localtime(grace_deadline).strftime("%Y-%m-%d %H:%M")}.'
        )
    if fee is None:
        percent = policy.no_show_fee_percent if policy else Decimal('0')
        fee = _money(booking.total_amount * percent / Decimal('100'))
    booking.status = 'no_show'
    booking.no_show_at = timezone.now()
    booking.no_show_fee = _money(fee)
    booking.deposit_retained = min(booking.amount_paid, booking.no_show_fee)
    booking.refund_amount = max(
        Decimal('0.00'), booking.amount_paid - booking.deposit_retained
    )
    booking.refund_status = 'pending' if booking.refund_amount else 'not_required'
    booking.save(update_fields=[
        'status', 'no_show_at', 'no_show_fee', 'deposit_retained',
        'refund_amount', 'refund_status',
    ])
    if booking.room_id:
        _sync_room_occupancy(booking.room, actor, f'Reservation {booking.reference} no-show')
    _audit_booking(
        actor,
        booking,
        'Reservation marked no-show',
        previous={'status': 'confirmed'},
        new={'status': 'no_show', 'fee': str(booking.no_show_fee)},
        request=request,
    )
    return booking


@transaction.atomic
def record_booking_payment(booking_id, *, actor, amount, method, reference='',
                           description='Reservation payment', request=None):
    from apps.frontdesk.models import FolioEntry

    booking = Booking.objects.select_for_update().get(pk=booking_id)
    amount = _money(amount)
    if amount <= 0:
        raise ReservationError('Payment amount must be greater than zero.')
    if amount > booking.total_amount - booking.amount_paid:
        raise ReservationError('Payment amount exceeds the outstanding reservation balance.')
    if not PaymentMethod.objects.filter(
        property=booking.property,
        code=method,
        is_active=True,
    ).exists():
        raise ReservationError('Select a supported payment method.')
    folio, _ = GuestFolio.objects.get_or_create(booking=booking)
    entry = FolioEntry.objects.create(
        folio=folio,
        entry_type='payment',
        description=description,
        amount=amount,
        payment_method=method,
        reference=reference.strip(),
        created_by=actor,
    )
    booking.amount_paid += amount
    booking.save(update_fields=['amount_paid'])
    _audit_booking(
        actor,
        booking,
        'Reservation payment recorded',
        new={
            'amount': str(amount),
            'method': method,
            'reference': reference.strip(),
            'folio_entry_id': entry.pk,
        },
        request=request,
    )
    return entry


@transaction.atomic
def process_booking_refund(booking_id, *, actor, amount, method, reference='',
                           request=None):
    booking = Booking.objects.select_for_update().select_related('property').get(
        pk=booking_id
    )
    amount = _money(amount)
    if booking.refund_status != 'pending':
        raise ReservationError('This booking has no pending refund.')
    if amount <= 0 or amount > booking.refund_amount:
        raise ReservationError('Refund amount exceeds the pending refund.')
    if not PaymentMethod.objects.filter(
        property=booking.property,
        code=method,
        is_active=True,
    ).exists():
        raise ReservationError('Select a supported refund method.')
    folio, _ = GuestFolio.objects.get_or_create(booking=booking)
    entry = FolioEntry.objects.create(
        folio=folio,
        entry_type='refund',
        description='Reservation refund',
        amount=amount,
        payment_method=method,
        reference=reference.strip(),
        created_by=actor,
    )
    booking.refund_amount -= amount
    booking.refund_status = (
        'processed' if booking.refund_amount == Decimal('0.00') else 'pending'
    )
    booking.save(update_fields=['refund_amount', 'refund_status'])
    _audit_booking(
        actor,
        booking,
        'Reservation refund processed',
        new={
            'amount': str(amount),
            'method': method,
            'reference': reference.strip(),
            'folio_entry_id': entry.pk,
            'remaining': str(booking.refund_amount),
        },
        request=request,
    )
    return entry


@transaction.atomic
def issue_corporate_invoice(booking_id, *, actor, request=None):
    booking = Booking.objects.select_for_update().select_related(
        'corporate_customer', 'property'
    ).get(pk=booking_id)
    if not booking.billing_to_corporate or booking.corporate_customer is None:
        raise ReservationError('This booking is not configured for direct billing.')
    if not booking.corporate_customer.direct_billing_enabled:
        raise ReservationError('Direct billing is disabled for this account.')
    if hasattr(booking, 'corporate_invoice'):
        raise ReservationError('A corporate invoice already exists for this booking.')
    invoice = CorporateInvoice.objects.create(
        booking=booking,
        customer=booking.corporate_customer,
        amount=booking.total_amount,
        due_date=timezone.localdate() + timedelta(
            days=booking.corporate_customer.payment_terms_days
        ),
        status='issued',
        issued_at=timezone.now(),
        created_by=actor,
    )
    _audit_booking(
        actor,
        booking,
        'Corporate invoice issued',
        new={
            'invoice': invoice.invoice_number,
            'amount': str(invoice.amount),
            'due_date': str(invoice.due_date),
        },
        request=request,
    )
    return invoice


@transaction.atomic
def record_corporate_invoice_payment(booking_id, *, actor, amount, method,
                                     reference='', request=None):
    booking = Booking.objects.select_for_update().select_related(
        'corporate_invoice', 'property'
    ).get(pk=booking_id)
    invoice = booking.corporate_invoice
    if invoice.status != 'issued':
        raise ReservationError('Only an issued corporate invoice can be paid.')
    amount = _money(amount)
    if amount <= 0 or amount > booking.balance:
        raise ReservationError('Payment amount exceeds the invoice balance.')
    if not PaymentMethod.objects.filter(
        property=booking.property,
        code=method,
        is_active=True,
    ).exists():
        raise ReservationError('Select a supported payment method.')
    entry = record_booking_payment(
        booking.pk,
        actor=actor,
        amount=amount,
        method=method,
        reference=reference,
        description=f'Corporate invoice {invoice.invoice_number}',
        request=request,
    )
    booking.refresh_from_db(fields=['amount_paid'])
    if booking.balance == Decimal('0.00'):
        invoice.status = 'paid'
        invoice.paid_at = timezone.now()
        invoice.save(update_fields=['status', 'paid_at'])
    return entry


@transaction.atomic
def create_group_booking(*, property_obj, name, organization, contact_name,
                         contact_phone, contact_email, arrival_date, departure_date,
                         room_ids, actor, notes='', request=None,
                         deposit_amount=Decimal('0'), discount_amount=Decimal('0'),
                         deposit_method='', deposit_reference='',
                         allocation_guests=None):
    if not room_ids:
        raise ReservationError('Select at least one room allocation.')
    if departure_date <= arrival_date:
        raise ReservationError('Departure must be after arrival.')
    rooms = list(
        Room.objects.select_for_update().select_related(
            'property', 'room_type', 'floor'
        ).filter(pk__in=room_ids).order_by('pk')
    )
    if len(rooms) != len(set(room_ids)):
        raise ReservationError('One or more selected rooms are invalid.')
    if any(room.property_id != property_obj.pk for room in rooms):
        raise ReservationError('All selected rooms must belong to this property.')
    for room in rooms:
        validate_room_availability(room, arrival_date, departure_date)
    gross_total = sum(
        (
            calculate_pricing(
                room,
                arrival_date,
                departure_date,
                adults=1,
                children=0,
            )['total_amount']
            for room in rooms
        ),
        start=Decimal('0.00'),
    )
    discount_amount = _money(discount_amount)
    deposit_amount = _money(deposit_amount)
    if discount_amount < 0 or discount_amount > gross_total:
        raise ReservationError('Group discount exceeds the group total.')
    if deposit_amount < 0 or deposit_amount > gross_total - discount_amount:
        raise ReservationError('Group deposit exceeds the payable group total.')
    per_room_discount = _money(discount_amount / len(rooms))
    remainder = discount_amount - per_room_discount * len(rooms)
    guest = None
    if not allocation_guests:
        guest = Guest.objects.create(
            first_name=contact_name.strip().split(' ', 1)[0],
            last_name=contact_name.strip().split(' ', 1)[1] if ' ' in contact_name.strip() else '',
            phone=contact_phone,
            email=contact_email,
        )
    group = GroupBooking.objects.create(
        property=property_obj,
        name=name,
        organization=organization,
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_email=contact_email,
        arrival_date=arrival_date,
        departure_date=departure_date,
        room_count=len(rooms),
        deposit_amount=deposit_amount,
        discount_amount=discount_amount,
        notes=notes,
        created_by=actor,
    )
    allocations = []
    for index, room in enumerate(rooms):
        allocation_guest = (allocation_guests or {}).get(room.pk)
        guest_for_room = guest
        if allocation_guest:
            guest_for_room = Guest.objects.create(
                first_name=allocation_guest['first_name'].strip(),
                last_name=allocation_guest['last_name'].strip(),
                phone=allocation_guest['phone'].strip(),
                email=allocation_guest.get('email', '').strip(),
            )
        elif guest_for_room is None:
            raise ReservationError(
                f'Enter guest details for room {room.number}.'
            )
        allocations.append(create_booking(
            guest=guest_for_room,
            room_id=room.pk,
            check_in=arrival_date,
            check_out=departure_date,
            adults=1,
            children=0,
            actor=actor,
            status='confirmed',
            source='direct',
            channel='front_desk',
            reservation_type='group',
            notes=f'Group {group.reference}',
            group_booking=group,
            request=request,
            discount=per_room_discount + (remainder if index == 0 else Decimal('0')),
        ))
    if deposit_amount:
        if not deposit_method:
            raise ReservationError('Select a payment method for the group deposit.')
        per_room_deposit = _money(deposit_amount / len(allocations))
        deposit_remainder = deposit_amount - per_room_deposit * len(allocations)
        for index, allocation in enumerate(allocations):
            record_booking_payment(
                allocation.pk,
                actor=actor,
                amount=per_room_deposit + (
                    deposit_remainder if index == 0 else Decimal('0')
                ),
                method=deposit_method,
                reference=deposit_reference,
                description=f'Group deposit {group.reference}',
                request=request,
            )
    record_audit(
        actor,
        'Group reservation created',
        'reservations',
        affected_model='GroupBooking',
        affected_id=group.pk,
        new={'reference': group.reference, 'allocations': [b.reference for b in allocations]},
        request=request,
    )
    return group, allocations


def require_reservation_permission(user, code, property_obj=None):
    if not user.is_authenticated:
        raise PermissionDenied
    manager = (
        user.is_superuser
        or user.role in ('super_admin', 'manager')
        or user.has_permission_code('system.manage_roles')
        or user.has_permission_code('system.manage_users')
    )
    legacy_roles = {
        'reservations.view': ('front_desk_manager', 'receptionist'),
        'reservations.create': ('front_desk_manager', 'receptionist'),
        'reservations.edit': ('front_desk_manager', 'receptionist'),
        'reservations.view_guests': ('front_desk_manager', 'receptionist'),
    }
    if not manager and not (
        user.has_permission_code(code)
        or user.role in legacy_roles.get(code, ())
    ):
        raise PermissionDenied
    if property_obj is not None and not manager:
        from apps.accounts.services import authorized_property_ids
        if property_obj.pk not in authorized_property_ids(user):
            raise PermissionDenied
