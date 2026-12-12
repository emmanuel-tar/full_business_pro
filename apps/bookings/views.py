import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import TruncMonth
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import authorized_property_ids
from apps.properties.models import Property
from apps.rooms.models import Floor, MaintenanceIssue, Room, RoomType

from .forms import (
    BookingCancellationForm,
    BookingPaymentForm,
    BookingRefundForm,
    CorporateCustomerForm,
    GroupBookingForm,
    PaymentMethodForm,
    ReservationPolicyForm,
    ReservationForm,
)
from .models import (
    Booking,
    CorporateCustomer,
    CorporateRate,
    GroupBooking,
    Guest,
    PaymentMethod,
)
from .services import (
    ReservationError,
    available_rooms,
    cancel_booking,
    confirm_booking,
    create_booking,
    create_group_booking,
    issue_corporate_invoice,
    mark_no_show,
    record_booking_payment,
    process_booking_refund,
    record_corporate_invoice_payment,
    require_reservation_permission,
    update_booking,
)
from apps.accounts.services import record_audit


MANAGER_ROLES = ('super_admin', 'manager')
FRONT_OFFICE_ROLES = ('front_desk_manager', 'receptionist')


def _is_manager(user):
    return (
        user.is_superuser
        or user.role in MANAGER_ROLES
        or user.has_permission_code('system.manage_roles')
        or user.has_permission_code('system.manage_users')
    )


def _property_ids(user):
    if _is_manager(user):
        return Property.objects.values_list('pk', flat=True)
    return authorized_property_ids(user)


def _booking_queryset(user):
    return Booking.objects.filter(property_id__in=_property_ids(user)).select_related(
        'guest', 'room', 'room__floor', 'room__room_type', 'property',
        'group_booking', 'corporate_customer',
    )


def _booking_for_user(user, pk):
    booking = get_object_or_404(_booking_queryset(user), pk=pk)
    require_reservation_permission(user, 'reservations.view', booking.property)
    return booking


def _resolve_guest(cleaned, *, update_existing=False, actor=None, request=None):
    guest = cleaned.get('existing_guest')
    if guest:
        if update_existing:
            previous = {}
            updated = {}
            for field in (
                'first_name', 'last_name', 'email', 'phone', 'alternative_phone',
                'nationality', 'id_type', 'id_number', 'address', 'special_requests',
            ):
                value = cleaned.get(field)
                if value is not None:
                    old_value = getattr(guest, field)
                    if old_value != value:
                        previous[field] = old_value
                        updated[field] = value
                    setattr(guest, field, value.strip() if isinstance(value, str) else value)
            guest.save()
            if previous and actor:
                record_audit(
                    actor,
                    'Guest details updated',
                    'reservations',
                    affected_model='Guest',
                    affected_id=guest.pk,
                    previous=previous,
                    new=updated,
                    request=request,
                )
        return guest
    property_obj = cleaned.get('property')
    email = cleaned.get('email', '').strip()
    phone = cleaned.get('phone', '').strip()
    existing = None
    scoped_guests = Guest.objects.filter(bookings__property=property_obj).distinct()
    if email and property_obj:
        existing = scoped_guests.filter(email__iexact=email).first()
    if existing is None and phone:
        existing = scoped_guests.filter(phone=phone).first()
    if existing:
        return existing
    return Guest.objects.create(
        first_name=cleaned['first_name'].strip(),
        last_name=cleaned['last_name'].strip(),
        email=email,
        phone=phone,
        alternative_phone=cleaned.get('alternative_phone', '').strip(),
        nationality=cleaned.get('nationality', '').strip(),
        id_type=cleaned.get('id_type', '').strip(),
        id_number=cleaned.get('id_number', '').strip(),
        address=cleaned.get('address', '').strip(),
        special_requests=cleaned.get('special_requests', '').strip(),
    )


@login_required
def booking_dashboard(request):
    require_reservation_permission(request.user, 'reservations.view')
    bookings = _booking_queryset(request.user)
    today = timezone.localdate()
    chart_rows = list(
        bookings.filter(created_at__date__gte=today - timedelta(days=180))
        .annotate(month=TruncMonth('created_at'))
        .values('month')
        .order_by('month')
    )
    trend_labels = [row['month'].strftime('%b %Y') for row in chart_rows]
    trend_values = [
        bookings.filter(
            created_at__year=row['month'].year,
            created_at__month=row['month'].month,
        ).count()
        for row in chart_rows
    ]
    context = {
        'summary': {
            'total': bookings.count(),
            'arrivals': bookings.filter(check_in=today, status__in=('pending', 'confirmed')).count(),
            'departures': bookings.filter(check_out=today, status='checked_in').count(),
            'staying': bookings.filter(
                status='checked_in', check_in__lte=today, check_out__gt=today
            ).count(),
            'upcoming': bookings.filter(
                status__in=('pending', 'confirmed'), check_in__gt=today
            ).count(),
            'pending': bookings.filter(status='pending').count(),
            'confirmed': bookings.filter(status='confirmed').count(),
            'cancelled': bookings.filter(status='cancelled').count(),
            'no_show': bookings.filter(status='no_show').count(),
        },
        'recent_bookings': bookings.order_by('-created_at')[:8],
        'upcoming_arrivals': bookings.filter(
            check_in__gte=today, status__in=('pending', 'confirmed')
        ).order_by('check_in')[:8],
        'upcoming_departures': bookings.filter(
            check_out__gte=today, status='checked_in'
        ).order_by('check_out')[:8],
        'trend_labels': trend_labels,
        'trend_values': trend_values,
        'summary_cards': [
            ('Total reservations', bookings.count(), 'fa-calendar-check'),
            ('Arrivals today', bookings.filter(
                check_in=today, status__in=('pending', 'confirmed')
            ).count(), 'fa-arrow-right-to-bracket'),
            ('In-house guests', bookings.filter(
                status='checked_in', check_in__lte=today, check_out__gt=today
            ).count(), 'fa-bed'),
            ('Pending', bookings.filter(status='pending').count(), 'fa-hourglass-half'),
        ],
    }
    return render(request, 'bookings/dashboard.html', context)


@login_required
def booking_list(request):
    require_reservation_permission(request.user, 'reservations.view')
    bookings = _booking_queryset(request.user)
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()
    property_id = request.GET.get('property', '').strip()
    check_in = request.GET.get('check_in', '').strip()
    check_out = request.GET.get('check_out', '').strip()
    if query:
        bookings = bookings.filter(
            Q(reference__icontains=query)
            | Q(guest__first_name__icontains=query)
            | Q(guest__last_name__icontains=query)
            | Q(guest__phone__icontains=query)
            | Q(room__number__icontains=query)
            | Q(corporate_customer__company_name__icontains=query)
        )
    if status:
        bookings = bookings.filter(status=status)
    if property_id:
        bookings = bookings.filter(property_id=property_id)
    if check_in:
        bookings = bookings.filter(check_in__gte=check_in)
    if check_out:
        bookings = bookings.filter(check_out__lte=check_out)
    page_obj = Paginator(bookings.order_by('-created_at'), 20).get_page(
        request.GET.get('page')
    )
    return render(request, 'bookings/list.html', {
        'bookings': page_obj.object_list,
        'page_obj': page_obj,
        'properties': Property.objects.filter(pk__in=_property_ids(request.user)),
        'filters': {
            'q': query, 'status': status, 'property': property_id,
            'check_in': check_in, 'check_out': check_out,
        },
        'status_choices': Booking.STATUS,
    })


@login_required
@transaction.atomic
def booking_create(request):
    require_reservation_permission(request.user, 'reservations.create')
    initial = {
        'check_in': request.GET.get('check_in') or timezone.localdate(),
        'check_out': request.GET.get('check_out') or timezone.localdate() + timedelta(days=1),
        'status': 'confirmed',
        'source': 'direct',
        'channel': 'front_desk',
        'reservation_type': 'individual',
    }
    if request.GET.get('room'):
        initial['room'] = request.GET['room']
    if request.GET.get('property'):
        initial['property'] = request.GET['property']
    form = ReservationForm(request.POST or None, user=request.user, initial=initial)
    if request.method == 'POST':
        if form.is_valid():
            data = form.cleaned_data
            require_reservation_permission(request.user, 'reservations.create', data['property'])
            if data['discount_amount']:
                require_reservation_permission(
                    request.user, 'reservations.change_rates', data['property']
                )
            if data['payment_amount']:
                require_reservation_permission(
                    request.user, 'finance.process_payment', data['property']
                )
            if data['status'] == 'waitlisted':
                pass
            if data['corporate_customer'] and data['corporate_customer'].property_id != data['property'].pk:
                form.add_error('corporate_customer', 'Select a corporate account for this property.')
            else:
                guest = _resolve_guest(data)
                try:
                    booking = create_booking(
                        guest=guest,
                        room_id=data['room'].pk if data['room'] else None,
                        property_obj=data['property'],
                        room_type_id=data['room_type'].pk if data['room_type'] else None,
                        check_in=data['check_in'],
                        check_out=data['check_out'],
                        adults=data['adults'],
                        children=data['children'],
                        actor=request.user,
                        status=data['status'],
                        source=data['source'],
                        channel=data['channel'],
                        reservation_type=data['reservation_type'],
                        notes=data['notes'],
                        discount=data['discount_amount'],
                        corporate_customer=data['corporate_customer'],
                        billing_to_corporate=data['billing_to_corporate'],
                        request=request,
                    )
                    if data['payment_amount']:
                        record_booking_payment(
                            booking.pk,
                            actor=request.user,
                            amount=data['payment_amount'],
                            method=data['payment_method'],
                            reference=data['payment_reference'],
                            request=request,
                        )
                except (ReservationError, ValueError) as error:
                    transaction.set_rollback(True)
                    form.add_error(None, str(error))
                else:
                    messages.success(request, f'Reservation {booking.reference} created.')
                    return redirect('booking_detail', pk=booking.pk)
    return render(request, 'bookings/form.html', {
        'form': form,
        'page_title': 'New reservation',
        'step': 1,
        'available_rooms_url': 'booking_availability',
    })


@login_required
@require_POST
def booking_refund(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'finance.process_refund', booking.property)
    form = BookingRefundForm(request.POST, property_obj=booking.property)
    if form.is_valid():
        try:
            process_booking_refund(
                booking.pk,
                actor=request.user,
                amount=form.cleaned_data['amount'],
                method=form.cleaned_data['method'],
                reference=form.cleaned_data['reference'],
                request=request,
            )
        except ReservationError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'Refund processed and recorded in the guest folio.')
    else:
        messages.error(request, 'Enter a valid refund amount and method.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
@require_POST
def corporate_invoice_issue(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(
        request.user, 'reservations.manage_corporate', booking.property
    )
    try:
        invoice = issue_corporate_invoice(
            booking.pk,
            actor=request.user,
            request=request,
        )
    except ReservationError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f'Corporate invoice {invoice.invoice_number} issued.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
@require_POST
def corporate_invoice_payment(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'finance.process_payment', booking.property)
    form = BookingPaymentForm(request.POST, property_obj=booking.property)
    if form.is_valid():
        try:
            record_corporate_invoice_payment(
                booking.pk,
                actor=request.user,
                amount=form.cleaned_data['amount'],
                method=form.cleaned_data['method'],
                reference=form.cleaned_data['reference'],
                request=request,
            )
        except ReservationError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'Corporate invoice payment recorded.')
    else:
        messages.error(request, 'Enter a valid invoice payment.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
def booking_availability(request):
    require_reservation_permission(request.user, 'reservations.view')
    property_obj = get_object_or_404(
        Property.objects.filter(pk__in=_property_ids(request.user)),
        pk=request.GET.get('property'),
    )
    try:
        check_in = date.fromisoformat(request.GET.get('check_in', ''))
        check_out = date.fromisoformat(request.GET.get('check_out', ''))
        adults = int(request.GET.get('adults', '1'))
        children = int(request.GET.get('children', '0'))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'message': 'Invalid availability criteria.'}, status=400)
    room_type = RoomType.objects.filter(
        property=property_obj, pk=request.GET.get('room_type') or None
    ).first()
    floor = Floor.objects.filter(
        property=property_obj, pk=request.GET.get('floor') or None
    ).first()
    if request.GET.get('room_type') and room_type is None:
        return JsonResponse({'ok': False, 'message': 'Invalid room type.'}, status=400)
    if request.GET.get('floor') and floor is None:
        return JsonResponse({'ok': False, 'message': 'Invalid floor.'}, status=400)
    try:
        rooms = available_rooms(
            property_obj=property_obj,
            check_in=check_in,
            check_out=check_out,
            room_type=room_type,
            floor=floor,
            adults=adults,
            children=children,
        )
    except ValueError as error:
        return JsonResponse({'ok': False, 'message': str(error)}, status=400)
    return JsonResponse({
        'ok': True,
        'rooms': [{
            'id': room.pk,
            'number': room.number,
            'room_type': room.room_type.name,
            'floor': room.floor.name,
            'rate': str(room.effective_rate),
            'currency': room.effective_currency,
        } for room in rooms],
    })


@login_required
def booking_detail(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'reservations.view_guests', booking.property)
    folio = getattr(booking, 'folio', None)
    entries = folio.entries.all() if folio else []
    can_cancel = request.user.has_permission_code('reservations.cancel') or _is_manager(request.user)
    can_no_show = request.user.has_permission_code('reservations.no_show') or _is_manager(request.user)
    can_edit = (
        request.user.has_permission_code('reservations.edit')
        or request.user.role in FRONT_OFFICE_ROLES
        or _is_manager(request.user)
    )
    can_payment = (
        request.user.has_permission_code('finance.process_payment')
        or request.user.role in ('cashier', 'accountant')
        or _is_manager(request.user)
    )
    can_refund = (
        request.user.has_permission_code('finance.process_refund')
        or _is_manager(request.user)
    )
    can_issue_invoice = (
        request.user.has_permission_code('reservations.manage_corporate')
        or _is_manager(request.user)
    )
    return render(request, 'bookings/detail.html', {
        'booking': booking,
        'folio': folio,
        'entries': entries,
        'payment_form': BookingPaymentForm(
            property_obj=booking.property
        ) if can_payment else None,
        'refund_form': BookingRefundForm(
            property_obj=booking.property
        ) if booking.refund_status == 'pending' and can_refund else None,
        'corporate_payment_form': BookingPaymentForm(
            property_obj=booking.property
        ) if getattr(booking, 'corporate_invoice', None)
        and booking.corporate_invoice.status == 'issued' else None,
        'cancellation_form': BookingCancellationForm(),
        'can_cancel': can_cancel,
        'can_no_show': can_no_show,
        'can_issue_invoice': can_issue_invoice,
        'can_edit': can_edit,
        'can_confirm': request.user.has_permission_code('reservations.approve') or _is_manager(request.user),
        'today': timezone.localdate(),
    })


@login_required
@transaction.atomic
def booking_update(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'reservations.edit', booking.property)
    initial = {
        'property': booking.property_id,
        'existing_guest': booking.guest_id,
        'first_name': booking.guest.first_name,
        'last_name': booking.guest.last_name,
        'email': booking.guest.email,
        'phone': booking.guest.phone,
        'check_in': booking.check_in,
        'check_out': booking.check_out,
        'room': booking.room_id,
        'room_type': booking.room_type_id,
        'adults': booking.adults,
        'children': booking.children,
        'status': booking.status if booking.status in ('pending', 'confirmed', 'waitlisted') else 'confirmed',
        'source': booking.source,
        'channel': booking.channel,
        'reservation_type': booking.reservation_type,
        'corporate_customer': booking.corporate_customer_id,
        'billing_to_corporate': booking.billing_to_corporate,
        'discount_amount': booking.discount_amount,
        'notes': booking.notes,
    }
    form = ReservationForm(request.POST or None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        require_reservation_permission(request.user, 'reservations.edit', data['property'])
        if data['property'].pk != booking.property_id:
            messages.error(request, 'A reservation cannot be moved to another property.')
            return redirect('bookings:edit', pk=booking.pk)
        if data['discount_amount'] != booking.discount_amount:
            require_reservation_permission(
                request.user, 'reservations.change_rates', booking.property
            )
        if booking.status != 'confirmed' and data['status'] == 'confirmed':
            require_reservation_permission(
                request.user, 'reservations.approve', booking.property
            )
        try:
            guest = _resolve_guest(
                data,
                update_existing=(
                    data['existing_guest'] is not None
                    and data['existing_guest'].pk == booking.guest_id
                ),
                actor=request.user,
                request=request,
            )
            updated = update_booking(
                booking.pk,
                actor=request.user,
                check_in=data['check_in'],
                check_out=data['check_out'],
                room_id=data['room'].pk if data['room'] else None,
                room_type_id=data['room_type'].pk if data['room_type'] else None,
                status=data['status'],
                guest=guest,
                adults=data['adults'],
                children=data['children'],
                notes=data['notes'],
                discount=data['discount_amount'],
                request=request,
                billing_to_corporate=data['billing_to_corporate'],
            )
        except (ReservationError, ValueError) as error:
            transaction.set_rollback(True)
            form.add_error(None, str(error))
        else:
            messages.success(request, f'Reservation {updated.reference} updated.')
            return redirect('booking_detail', pk=updated.pk)
    return render(request, 'bookings/form.html', {
        'form': form,
        'page_title': f'Edit reservation {booking.reference}',
        'booking': booking,
        'step': 1,
        'available_rooms_url': 'booking_availability',
    })


@login_required
@require_POST
def booking_confirm(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'reservations.approve', booking.property)
    try:
        confirm_booking(booking.pk, request.user, request)
    except (ReservationError, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, 'Reservation confirmed.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
@require_POST
def booking_cancel(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'reservations.cancel', booking.property)
    form = BookingCancellationForm(request.POST)
    if form.is_valid():
        try:
            if form.cleaned_data['cancellation_fee']:
                require_reservation_permission(
                    request.user, 'reservations.change_rates', booking.property
                )
            cancel_booking(
                booking.pk,
                actor=request.user,
                reason=form.cleaned_data['reason'],
                cancellation_fee=form.cleaned_data['cancellation_fee'],
                request=request,
            )
        except ReservationError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'Reservation cancelled. Any refund remains pending finance processing.')
    else:
        messages.error(request, 'Enter a cancellation reason and a valid fee.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
@require_POST
def booking_no_show(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'reservations.no_show', booking.property)
    try:
        mark_no_show(booking.pk, actor=request.user, request=request)
    except (ReservationError, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, 'Reservation marked as no-show; room inventory released.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
@require_POST
def booking_payment(request, pk):
    booking = _booking_for_user(request.user, pk)
    require_reservation_permission(request.user, 'finance.process_payment', booking.property)
    form = BookingPaymentForm(request.POST, property_obj=booking.property)
    if form.is_valid():
        data = form.cleaned_data
        try:
            record_booking_payment(
                booking.pk,
                actor=request.user,
                amount=data['amount'],
                method=data['method'],
                reference=data['reference'],
                description=data['description'],
                request=request,
            )
        except ReservationError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'Payment receipt recorded in the guest folio.')
    else:
        messages.error(request, 'Enter a valid payment amount and method.')
    return redirect('booking_detail', pk=booking.pk)


@login_required
def booking_calendar(request):
    require_reservation_permission(request.user, 'reservations.view')
    today = timezone.localdate()
    mode = request.GET.get('view', 'week')
    try:
        anchor = date.fromisoformat(request.GET.get('date', today.isoformat()))
    except ValueError:
        anchor = today
    if mode == 'day':
        start = anchor
        days = [start]
    elif mode == 'month':
        start = anchor.replace(day=1)
        count = calendar.monthrange(anchor.year, anchor.month)[1]
        days = [start + timedelta(days=n) for n in range(count)]
    else:
        mode = 'week'
        start = anchor - timedelta(days=anchor.weekday())
        days = [start + timedelta(days=n) for n in range(7)]
    end = days[-1] + timedelta(days=1)
    property_id = request.GET.get('property')
    property_obj = None
    if property_id:
        property_obj = Property.objects.filter(
            pk__in=_property_ids(request.user), pk=property_id
        ).first()
    if property_obj is None:
        property_obj = Property.objects.filter(
            pk__in=_property_ids(request.user)
        ).first()
    room_queryset = property_obj.rooms.filter(
        is_active=True
    ).select_related('room_type', 'floor') if property_obj else Room.objects.none()
    if request.GET.get('floor'):
        room_queryset = room_queryset.filter(floor_id=request.GET['floor'])
    if request.GET.get('room_type'):
        room_queryset = room_queryset.filter(room_type_id=request.GET['room_type'])
    room_ids = [room.pk for room in room_queryset]
    maintenance_room_ids = set(MaintenanceIssue.objects.filter(
        room_id__in=room_ids,
        status__in=('reported', 'assigned', 'in_progress'),
    ).values_list('room_id', flat=True))
    bookings = _booking_queryset(request.user).filter(
        room_id__in=room_ids,
        check_in__lt=end,
        check_out__gt=start,
        status__in=('pending', 'confirmed', 'checked_in'),
    ).order_by('check_in')
    status_filter = request.GET.get('status', '').strip()
    if status_filter in ('pending', 'confirmed', 'checked_in'):
        bookings = bookings.filter(status=status_filter)
    booking_by_room = {}
    for room_id in room_ids:
        booking_by_room[room_id] = [
            booking for booking in bookings
            if booking.room_id == room_id
        ]
    calendar_rows = []
    for room in room_queryset:
        room_bookings = booking_by_room.get(room.pk, [])
        maintenance = (
            room.status == 'out_of_order'
            or room.maintenance_status != 'operational'
            or room.pk in maintenance_room_ids
        )
        cells = []
        for day in days:
            active_booking = next(
                (booking for booking in room_bookings
                 if booking.check_in <= day < booking.check_out),
                None,
            )
            cells.append({
                'day': day,
                'booking': active_booking,
                'maintenance': maintenance,
                'arrival': active_booking is not None and active_booking.check_in == day,
                'departure': active_booking is not None and active_booking.check_out == day + timedelta(days=1),
            })
        calendar_rows.append({'room': room, 'cells': cells})
    return render(request, 'bookings/calendar.html', {
        'days': days,
        'calendar_rows': calendar_rows,
        'view_mode': mode,
        'anchor': anchor,
        'today': today,
        'previous_date': (start - timedelta(days=len(days))).isoformat(),
        'next_date': end.isoformat(),
        'property_obj': property_obj,
        'properties': Property.objects.filter(pk__in=_property_ids(request.user)),
        'floors': Floor.objects.filter(property=property_obj, is_active=True) if property_obj else [],
        'room_types': RoomType.objects.filter(property=property_obj, is_active=True) if property_obj else [],
        'status_filter': status_filter,
    })


@login_required
def group_booking_list(request):
    require_reservation_permission(request.user, 'reservations.view')
    groups = GroupBooking.objects.filter(
        property_id__in=_property_ids(request.user)
    ).prefetch_related('allocations__room', 'allocations__guest')
    return render(request, 'bookings/groups.html', {'groups': groups})


@login_required
@transaction.atomic
def group_booking_create(request):
    require_reservation_permission(request.user, 'reservations.create')
    form = GroupBookingForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        require_reservation_permission(request.user, 'reservations.create', data['property'])
        try:
            group, allocations = create_group_booking(
                property_obj=data['property'],
                name=data['name'],
                organization=data['organization'],
                contact_name=data['contact_name'],
                contact_phone=data['contact_phone'],
                contact_email=data['contact_email'],
                arrival_date=data['arrival_date'],
                departure_date=data['departure_date'],
                room_ids=[room.pk for room in data['rooms']],
                actor=request.user,
                notes=data['notes'],
                request=request,
                deposit_amount=data['deposit_amount'],
                discount_amount=data['discount_amount'],
                deposit_method=data['deposit_method'],
                deposit_reference=data['deposit_reference'],
                allocation_guests={
                    room.pk: {
                        'first_name': data[f'guest_{room.pk}_first_name'],
                        'last_name': data[f'guest_{room.pk}_last_name'],
                        'phone': data[f'guest_{room.pk}_phone'],
                        'email': data[f'guest_{room.pk}_email'],
                    }
                    for room in data['rooms']
                },
            )
        except (ReservationError, ValueError) as error:
            transaction.set_rollback(True)
            form.add_error(None, str(error))
        else:
            messages.success(request, f'Group {group.reference} created with {len(allocations)} allocations.')
            return redirect('group_booking_list')
    return render(request, 'bookings/group_form.html', {'form': form})


@login_required
def corporate_customer_list(request):
    require_reservation_permission(request.user, 'reservations.manage_corporate')
    customers = CorporateCustomer.objects.filter(
        property_id__in=_property_ids(request.user)
    ).prefetch_related('bookings')
    query = request.GET.get('q', '').strip()
    if query:
        customers = customers.filter(
            Q(company_name__icontains=query)
            | Q(contact_name__icontains=query)
            | Q(contact_email__icontains=query)
        )
    customer_list = list(customers)
    for customer in customer_list:
        reservations = list(customer.bookings.all())
        customer.booking_count = len(reservations)
        customer.outstanding_balance = sum(
            (booking.balance for booking in reservations
             if booking.status not in ('cancelled', 'no_show')),
            start=Decimal('0.00'),
        )
    return render(request, 'bookings/corporate.html', {'customers': customer_list})


@login_required
def corporate_customer_create(request):
    require_reservation_permission(request.user, 'reservations.manage_corporate')
    form = CorporateCustomerForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        require_reservation_permission(
            request.user, 'reservations.manage_corporate',
            form.cleaned_data['property'],
        )
        customer = form.save()
        messages.success(request, f'{customer.company_name} added.')
        return redirect('corporate_customer_list')
    return render(request, 'bookings/corporate_form.html', {
        'form': form, 'page_title': 'Add corporate customer',
    })


@login_required
def corporate_rate_create(request, customer_pk):
    customer = get_object_or_404(
        CorporateCustomer.objects.filter(property_id__in=_property_ids(request.user)),
        pk=customer_pk,
    )
    require_reservation_permission(request.user, 'reservations.manage_corporate', customer.property)
    room_types = RoomType.objects.filter(property=customer.property, is_active=True)
    if request.method == 'POST':
        try:
            room_type = room_types.get(pk=request.POST.get('room_type'))
            nightly_rate = Decimal(request.POST.get('nightly_rate', ''))
            starts_on = date.fromisoformat(request.POST.get('starts_on', ''))
            ends_raw = request.POST.get('ends_on', '').strip()
            ends_on = date.fromisoformat(ends_raw) if ends_raw else None
            if nightly_rate < 0 or ends_on and ends_on < starts_on:
                raise ValueError('Enter a non-negative rate and valid date range.')
        except (ValueError, TypeError, RoomType.DoesNotExist):
            messages.error(request, 'Enter a valid room type, contracted rate, and date range.')
        else:
            CorporateRate.objects.create(
                customer=customer,
                room_type=room_type,
                nightly_rate=nightly_rate,
                starts_on=starts_on,
                ends_on=ends_on,
            )
            messages.success(request, 'Contracted rate saved.')
            return redirect('corporate_customer_list')
    return render(request, 'bookings/corporate_rate_form.html', {
        'customer': customer,
        'room_types': room_types,
        'today': timezone.localdate(),
    })


@login_required
def reservation_policy(request):
    property_queryset = Property.objects.filter(pk__in=_property_ids(request.user))
    selected_property_id = request.GET.get('property') or request.POST.get('property')
    if not selected_property_id:
        selected = property_queryset.first()
        selected_property_id = selected.pk if selected else None
    property_obj = get_object_or_404(
        property_queryset,
        pk=selected_property_id,
    )
    require_reservation_permission(
        request.user, 'system.edit_settings', property_obj
    )
    from .models import ReservationPolicy
    policy, _ = ReservationPolicy.objects.get_or_create(property=property_obj)
    previous = {
        'tax_percent': str(policy.tax_percent),
        'service_charge_percent': str(policy.service_charge_percent),
        'pending_holds_inventory': policy.pending_holds_inventory,
        'arrival_grace_hours': policy.arrival_grace_hours,
        'no_show_fee_percent': str(policy.no_show_fee_percent),
    }
    form = ReservationPolicyForm(request.POST or None, instance=policy)
    if request.method == 'POST' and form.is_valid():
        policy = form.save(commit=False)
        policy.property = property_obj
        policy.save()
        record_audit(
            request.user,
            'Reservation policy updated',
            'reservations',
            affected_model='ReservationPolicy',
            affected_id=policy.pk,
            previous=previous,
            new={
                'tax_percent': str(policy.tax_percent),
                'service_charge_percent': str(policy.service_charge_percent),
                'pending_holds_inventory': policy.pending_holds_inventory,
                'arrival_grace_hours': policy.arrival_grace_hours,
                'no_show_fee_percent': str(policy.no_show_fee_percent),
            },
            request=request,
        )
        messages.success(request, 'Reservation policy saved.')
        return redirect(f'{request.path}?property={property_obj.pk}')
    return render(request, 'bookings/policy_form.html', {
        'property_obj': property_obj,
        'form': form,
        'properties': Property.objects.filter(pk__in=_property_ids(request.user)),
    })


@login_required
def payment_method_manage(request, pk=None):
    property_queryset = Property.objects.filter(pk__in=_property_ids(request.user))
    selected_property_id = request.GET.get('property') or request.POST.get('property')
    if selected_property_id:
        property_obj = get_object_or_404(property_queryset, pk=selected_property_id)
    else:
        property_obj = property_queryset.first()
        if property_obj is None:
            raise Http404('No authorized property is available.')
    require_reservation_permission(
        request.user, 'system.edit_settings', property_obj
    )
    method = get_object_or_404(
        PaymentMethod.objects.filter(property=property_obj),
        pk=pk,
    ) if pk else None
    form = PaymentMethodForm(request.POST or None, instance=method)
    if request.method == 'POST' and form.is_valid():
        payment_method = form.save(commit=False)
        payment_method.property = property_obj
        payment_method.save()
        if payment_method.is_default:
            PaymentMethod.objects.filter(
                property=property_obj,
                is_default=True,
            ).exclude(pk=payment_method.pk).update(is_default=False)
        messages.success(request, f'Payment method {payment_method.name} saved.')
        return redirect(f'{request.path}?property={property_obj.pk}')
    return render(request, 'bookings/payment_methods.html', {
        'property_obj': property_obj,
        'properties': property_queryset,
        'form': form,
        'methods': PaymentMethod.objects.filter(property=property_obj),
        'editing': method,
    })
