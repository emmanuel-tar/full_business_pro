from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.bookings.models import Booking, Guest
from apps.rooms.models import Floor, MaintenanceIssue, Room

from .forms import (
    FolioEntryForm,
    HousekeepingTaskForm,
    MaintenanceIssueForm,
    MaintenanceIssueUpdateForm,
    RoomTransferForm,
    StayExtensionForm,
)
from .models import FolioEntry, GuestFolio, HousekeepingTask, RoomStatusLog
from .permissions import (
    can_inspect_room,
    can_manage_housekeeping,
    can_manage_maintenance,
    can_manage_reservations,
)
from .services import (
    RoomOperationError,
    change_room,
    check_in_booking,
    check_out_booking,
    extend_stay,
    mark_room_out_of_order,
    restore_room,
    update_room_state,
)


ACTIVE_BOOKINGS = ('pending', 'confirmed', 'checked_in')


def _json_error(message, status=400):
    return JsonResponse({'ok': False, 'message': message}, status=status)


def _json_success(message):
    return JsonResponse({'ok': True, 'message': message})


@login_required
def room_rack(request):
    rooms = Room.objects.filter(is_active=True).select_related('room_type', 'floor')
    query = request.GET.get('q', '').strip()
    floor = request.GET.get('floor', '')
    category = request.GET.get('category', '')
    occupancy = request.GET.get('occupancy', '')
    housekeeping = request.GET.get('housekeeping', '')
    maintenance = request.GET.get('maintenance', '')

    if query:
        rooms = rooms.filter(
            Q(number__icontains=query)
            | Q(bookings__guest__first_name__icontains=query)
            | Q(bookings__guest__last_name__icontains=query)
        ).distinct()
    if floor:
        rooms = rooms.filter(floor=floor)
    if category:
        rooms = rooms.filter(room_type_id=category)
    if occupancy:
        rooms = rooms.filter(status=occupancy)
    if housekeeping:
        rooms = rooms.filter(housekeeping_status=housekeeping)
    if maintenance == 'active':
        rooms = rooms.filter(
            Q(maintenance_status__in=('maintenance', 'out_of_order'))
            | Q(maintenance_issues__status__in=('reported', 'assigned', 'in_progress'))
        ).distinct()
    elif maintenance == 'none':
        rooms = rooms.exclude(
            Q(maintenance_status__in=('maintenance', 'out_of_order'))
            | Q(maintenance_issues__status__in=('reported', 'assigned', 'in_progress'))
        )

    rooms = rooms.order_by('floor', 'number')
    grouped = defaultdict(list)
    for room in rooms:
        floor_key = (
            room.floor.property_id,
            room.floor.number,
            room.floor.name,
        )
        grouped[floor_key].append(room)
    room_groups = [
        {'floor': floor_key[2], 'rooms': grouped_rooms}
        for floor_key, grouped_rooms in sorted(grouped.items())
    ]

    all_rooms = Room.objects.filter(is_active=True)
    summary = {
        'total': all_rooms.count(),
        'available': all_rooms.filter(status='available').count(),
        'occupied': all_rooms.filter(status='occupied').count(),
        'reserved': all_rooms.filter(status='reserved').count(),
        'dirty': all_rooms.filter(housekeeping_status='dirty').count(),
        'cleaning': all_rooms.filter(housekeeping_status='cleaning').count(),
        'awaiting_inspection': HousekeepingTask.objects.filter(status='completed').count(),
        'out_of_order': all_rooms.filter(
            Q(status='out_of_order') | Q(maintenance_status='out_of_order')
        ).count(),
    }
    summary_items = [
        ('Total rooms', summary['total'], 'fa-bed'),
        ('Available', summary['available'], 'fa-circle-check'),
        ('Occupied', summary['occupied'], 'fa-user-group'),
        ('Reserved', summary['reserved'], 'fa-calendar-check'),
        ('Dirty', summary['dirty'], 'fa-soap'),
        ('Cleaning', summary['cleaning'], 'fa-broom'),
        ('Awaiting inspection', summary['awaiting_inspection'], 'fa-magnifying-glass'),
        ('Out of order', summary['out_of_order'], 'fa-triangle-exclamation'),
    ]
    current_bookings = {
        booking.room_id: booking
        for booking in Booking.objects.filter(status='checked_in').select_related(
            'guest', 'room'
        )
    }
    upcoming = Booking.objects.filter(
        status__in=('pending', 'confirmed'),
        check_in__gte=timezone.localdate(),
    ).select_related('guest', 'room').order_by('check_in')[:8]

    context = {
        'room_groups': room_groups,
        'summary': summary,
        'summary_items': summary_items,
        'current_bookings': current_bookings,
        'upcoming_reservations': upcoming,
        'floors': Floor.objects.filter(
            property__rooms__is_active=True
        ).distinct().order_by('number'),
        'categories': Room.objects.filter(is_active=True).values(
            'room_type_id', 'room_type__name'
        ).distinct().order_by('room_type__name'),
        'filters': {
            'q': query,
            'floor': floor,
            'category': category,
            'occupancy': occupancy,
            'housekeeping': housekeeping,
            'maintenance': maintenance,
        },
        'occupancy_choices': Room.STATUS,
        'housekeeping_choices': Room.HOUSEKEEPING_STATUS,
        'can_manage_reservations': can_manage_reservations(request.user),
        'can_manage_housekeeping': can_manage_housekeeping(request.user),
        'can_manage_maintenance': can_manage_maintenance(request.user),
        'can_inspect_room': can_inspect_room(request.user),
    }
    return render(request, 'frontdesk/room_rack.html', context)


@login_required
def room_detail(request, pk):
    room = get_object_or_404(
        Room.objects.select_related('room_type'), pk=pk, is_active=True
    )
    current_booking = Booking.objects.filter(
        room=room, status='checked_in'
    ).select_related('guest').first()
    next_booking = Booking.objects.filter(
        room=room,
        status__in=('pending', 'confirmed'),
        check_out__gt=timezone.localdate(),
    ).select_related('guest').order_by('check_in').first()
    maintenance_issues = list(
        room.maintenance_issues.select_related('reported_by', 'assigned_to')[:10]
    )
    context = {
        'room': room,
        'current_booking': current_booking,
        'next_booking': next_booking,
        'maintenance_issues': maintenance_issues,
        'maintenance_updates': {
            issue.pk: MaintenanceIssueUpdateForm(instance=issue)
            for issue in maintenance_issues
        },
        'history': room.status_history.select_related('changed_by')[:12],
        'maintenance_form': MaintenanceIssueForm(),
        'extension_form': StayExtensionForm(),
        'can_manage_reservations': can_manage_reservations(request.user),
        'can_manage_housekeeping': can_manage_housekeeping(request.user),
        'can_manage_maintenance': can_manage_maintenance(request.user),
        'can_inspect_room': can_inspect_room(request.user),
    }
    template = (
        'frontdesk/_room_detail.html'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest'
        else 'frontdesk/room_detail.html'
    )
    return render(request, template, context)


@login_required
@require_POST
@transaction.atomic
def check_in(request, pk):
    if not can_manage_reservations(request.user):
        raise PermissionDenied
    try:
        booking = check_in_booking(pk, request.user)
    except (Booking.DoesNotExist, RoomOperationError) as error:
        messages.error(request, str(error))
        return redirect('booking_list')
    messages.success(
        request, f'{booking.guest} checked in to room {booking.room.number}.'
    )
    return redirect('guest_folio', pk=booking.pk)


@login_required
@require_POST
@transaction.atomic
def check_out(request, pk):
    if not can_manage_reservations(request.user):
        raise PermissionDenied
    try:
        booking = check_out_booking(pk, request.user)
    except (Booking.DoesNotExist, RoomOperationError) as error:
        messages.error(request, str(error))
        return redirect('guest_folio', pk=pk)
    messages.success(request, 'Guest checked out. The room is dirty and awaiting cleaning.')
    return redirect('room_rack')


@login_required
def guest_folio(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related('guest', 'room', 'room__room_type'), pk=pk
    )
    folio, _ = GuestFolio.objects.get_or_create(booking=booking)
    form = FolioEntryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if folio.closed_at:
            messages.error(request, 'This folio is closed and cannot be changed.')
        else:
            entry = form.save(commit=False)
            entry.folio = folio
            entry.created_by = request.user
            if entry.amount <= 0:
                messages.error(request, 'Amount must be greater than zero.')
            elif entry.entry_type == 'payment' and not entry.payment_method:
                messages.error(request, 'Select a payment method.')
            elif entry.entry_type == 'refund' and entry.amount > (
                folio.payments_total - sum(
                    (x.amount for x in folio.entries.filter(entry_type='refund')),
                    Decimal('0.00'),
                )
            ):
                messages.error(request, 'Refund cannot exceed payments already recorded.')
            else:
                entry.save()
                if entry.entry_type in ['payment', 'refund']:
                    booking.amount_paid = (
                        folio.payments_total
                        - sum(
                            (x.amount for x in folio.entries.filter(entry_type='refund')),
                            Decimal('0.00'),
                        )
                    )
                    booking.save(update_fields=['amount_paid'])
                messages.success(request, 'Folio entry recorded successfully.')
                return redirect('guest_folio', pk=booking.pk)
    entries = folio.entries.all()
    charges = sum(
        (e.amount for e in entries if e.entry_type == 'charge'), Decimal('0.00')
    )
    payments = sum(
        (e.amount for e in entries if e.entry_type == 'payment'), Decimal('0.00')
    )
    refunds = sum(
        (e.amount for e in entries if e.entry_type == 'refund'), Decimal('0.00')
    )
    return render(
        request,
        'frontdesk/folio.html',
        {
            'booking': booking,
            'folio': folio,
            'entries': entries,
            'form': form,
            'charges': charges,
            'payments': payments,
            'refunds': refunds,
            'balance': charges + refunds - payments,
        },
    )


@login_required
@transaction.atomic
def room_transfer(request, pk):
    if not can_manage_reservations(request.user):
        raise PermissionDenied
    booking = get_object_or_404(
        Booking.objects.select_for_update().select_related('room'), pk=pk
    )
    form = RoomTransferForm(request.POST or None, booking=booking)
    if request.method == 'POST' and form.is_valid():
        try:
            change_room(
                booking.pk,
                form.cleaned_data['room'].pk,
                request.user,
                form.cleaned_data['reason'],
            )
        except RoomOperationError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'Guest room transfer completed.')
            return redirect('guest_folio', pk=booking.pk)
    return render(
        request,
        'frontdesk/room_transfer.html',
        {'booking': booking, 'form': form},
    )


@login_required
@require_POST
@transaction.atomic
def extend_stay_action(request, pk):
    if not can_manage_reservations(request.user):
        raise PermissionDenied
    form = StayExtensionForm(request.POST)
    if not form.is_valid():
        return _json_error('Enter a valid new check-out date.')
    try:
        booking = extend_stay(pk, form.cleaned_data['check_out'], request.user)
    except (Booking.DoesNotExist, RoomOperationError, ValueError) as error:
        return _json_error(str(error))
    return _json_success(f'Stay extended to {booking.check_out:%d %b %Y}.')


@login_required
def housekeeping_list(request):
    tasks = HousekeepingTask.objects.select_related(
        'room', 'assigned_to', 'booking__guest'
    ).order_by('-created_at')
    return render(
        request,
        'frontdesk/housekeeping.html',
        {
            'tasks': tasks,
            'task_statuses': HousekeepingTask.STATUSES,
            'can_manage_housekeeping': can_manage_housekeeping(request.user),
            'can_inspect_room': can_inspect_room(request.user),
            'housekeeping_staff': User.objects.filter(
                role__in=('housekeeping', 'housekeeping_supervisor')
            ).order_by('first_name', 'username'),
        },
    )


@login_required
@require_POST
@transaction.atomic
def housekeeping_update(request, pk):
    if not can_manage_housekeeping(request.user):
        raise PermissionDenied
    task = get_object_or_404(HousekeepingTask.objects.select_for_update(), pk=pk)
    status = request.POST.get('status')
    allowed = dict(HousekeepingTask.STATUSES)
    if status not in allowed:
        messages.error(request, 'Invalid housekeeping status.')
        return redirect('housekeeping_list')
    if status == 'inspected' and not can_inspect_room(request.user):
        raise PermissionDenied
    if status in ('assigned', 'in_progress', 'completed') and (
        task.assigned_to_id not in (None, request.user.pk)
        and not can_inspect_room(request.user)
    ):
        raise PermissionDenied
    assigned_to_id = request.POST.get('assigned_to')
    if assigned_to_id and can_inspect_room(request.user):
        task.assigned_to_id = assigned_to_id
    task.status = status
    if status in ('completed', 'inspected'):
        task.completed_at = timezone.now()
    task.save(update_fields=['assigned_to', 'status', 'completed_at'])
    room = Room.objects.select_for_update().get(pk=task.room_id)
    if status == 'in_progress':
        update_room_state(
            room, request.user, 'Cleaning started', housekeeping='cleaning'
        )
    elif status == 'completed':
        update_room_state(
            room, request.user, 'Cleaning completed', housekeeping='cleaning'
        )
    elif status == 'inspected':
        update_room_state(
            room, request.user, 'Room inspected', housekeeping='inspected'
        )
        from .services import sync_room_occupancy
        sync_room_occupancy(room, request.user, 'Inspection completed')
    messages.success(request, 'Housekeeping task updated.')
    return redirect('housekeeping_list')


@login_required
@require_POST
@transaction.atomic
def housekeeping_action(request, pk, action):
    if not can_manage_housekeeping(request.user):
        raise PermissionDenied
    task = get_object_or_404(HousekeepingTask.objects.select_for_update(), pk=pk)
    room = Room.objects.select_for_update().get(pk=task.room_id)
    if action == 'accept':
        if task.status != 'pending':
            return _json_error('This task has already been accepted.')
        task.assigned_to = request.user
        task.status = 'assigned'
        task.save(update_fields=['assigned_to', 'status'])
        update_room_state(
            room, request.user, 'Housekeeping task accepted', housekeeping='dirty'
        )
        return _json_success('Cleaning assignment accepted.')
    if action == 'start':
        if task.assigned_to_id != request.user.pk and not can_inspect_room(request.user):
            raise PermissionDenied
        task.status = 'in_progress'
        task.save(update_fields=['status'])
        update_room_state(
            room, request.user, 'Cleaning started', housekeeping='cleaning'
        )
        return _json_success('Cleaning started.')
    if action == 'complete':
        if task.assigned_to_id != request.user.pk and not can_inspect_room(request.user):
            raise PermissionDenied
        task.status = 'completed'
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'completed_at'])
        update_room_state(
            room, request.user, 'Cleaning completed', housekeeping='cleaning'
        )
        return _json_success('Cleaning completed; room awaits inspection.')
    if action == 'inspect':
        if not can_inspect_room(request.user):
            raise PermissionDenied
        task.status = 'inspected'
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'completed_at'])
        update_room_state(
            room, request.user, 'Room inspected', housekeeping='inspected'
        )
        from .services import sync_room_occupancy
        sync_room_occupancy(room, request.user, 'Inspection completed')
        return _json_success('Room inspected and released.')
    return _json_error('Unknown housekeeping action.', status=404)


@login_required
@require_POST
@transaction.atomic
def maintenance_issue_create(request, pk):
    if not can_manage_maintenance(request.user):
        raise PermissionDenied
    room = get_object_or_404(Room.objects.select_for_update(), pk=pk, is_active=True)
    form = MaintenanceIssueForm(request.POST)
    if not form.is_valid():
        return _json_error('Complete the maintenance issue details.')
    issue = form.save(commit=False)
    issue.room = room
    issue.reported_by = request.user
    issue.save()
    RoomStatusLog.objects.create(
        room=room,
        changed_by=request.user,
        action='Maintenance issue reported',
        old_status=room.status,
        new_status=room.status,
        previous_housekeeping=room.housekeeping_status,
        new_housekeeping=room.housekeeping_status,
        reason=f'{issue.title}: {issue.description}',
    )
    return _json_success('Maintenance issue reported.')


@login_required
@require_POST
@transaction.atomic
def maintenance_issue_update(request, pk, issue_pk):
    if not can_manage_maintenance(request.user):
        raise PermissionDenied
    issue = get_object_or_404(
        MaintenanceIssue.objects.select_for_update(),
        pk=issue_pk,
        room_id=pk,
    )
    form = MaintenanceIssueUpdateForm(request.POST, instance=issue)
    if not form.is_valid():
        return _json_error('Complete the maintenance update.')
    issue = form.save(commit=False)
    if issue.status == 'in_progress' and issue.started_at is None:
        issue.started_at = timezone.now()
    if issue.status in ('resolved', 'cancelled') and issue.resolved_at is None:
        issue.resolved_at = timezone.now()
    issue.save()
    RoomStatusLog.objects.create(
        room_id=pk,
        changed_by=request.user,
        action='Maintenance issue updated',
        old_status=issue.room.status,
        new_status=issue.room.status,
        previous_housekeeping=issue.room.housekeeping_status,
        new_housekeeping=issue.room.housekeeping_status,
        reason=f'{issue.title}: {issue.get_status_display()}',
    )
    return _json_success('Maintenance issue updated.')


@login_required
@require_POST
@transaction.atomic
def mark_out_of_order(request, pk):
    if not can_manage_maintenance(request.user):
        raise PermissionDenied
    room = get_object_or_404(Room.objects.select_for_update(), pk=pk)
    issue = get_object_or_404(
        MaintenanceIssue.objects.select_for_update(),
        pk=request.POST.get('issue'),
        room=room,
    )
    try:
        mark_room_out_of_order(room, request.user, issue, request.POST.get('notes', ''))
    except RoomOperationError as error:
        return _json_error(str(error))
    if issue.status == 'reported':
        issue.status = 'assigned'
        issue.save(update_fields=['status'])
    return _json_success('Room marked out of order.')


@login_required
@require_POST
@transaction.atomic
def restore_room_action(request, pk):
    if not can_manage_maintenance(request.user):
        raise PermissionDenied
    room = get_object_or_404(Room.objects.select_for_update(), pk=pk)
    issue = get_object_or_404(
        MaintenanceIssue.objects.select_for_update(),
        pk=request.POST.get('issue'),
        room=room,
    )
    if issue.status not in ('resolved', 'cancelled'):
        return _json_error('Resolve the maintenance issue before restoring the room.')
    try:
        restore_room(room, request.user, request.POST.get('notes', ''))
    except RoomOperationError as error:
        return _json_error(str(error))
    return _json_success('Room restored and ready for inspection.')


@login_required
@require_POST
@transaction.atomic
def mark_room_dirty(request, pk):
    if not can_manage_housekeeping(request.user):
        raise PermissionDenied
    room = get_object_or_404(Room.objects.select_for_update(), pk=pk)
    if room.status == 'occupied':
        return _json_error('An occupied room cannot be marked dirty.')
    update_room_state(
        room, request.user, 'Room marked dirty', housekeeping='dirty'
    )
    if not HousekeepingTask.objects.filter(
        room=room,
        status__in=('pending', 'assigned', 'in_progress', 'completed'),
    ).exists():
        HousekeepingTask.objects.create(
            room=room,
            status='pending',
            notes='Manual cleaning request',
        )
    return _json_success('Room marked dirty.')


@login_required
def receipt(request, entry_id):
    entry = get_object_or_404(
        FolioEntry.objects.select_related(
            'folio__booking__guest', 'folio__booking__room'
        ),
        pk=entry_id,
        entry_type='payment',
    )
    return render(
        request,
        'frontdesk/receipt.html',
        {'entry': entry, 'booking': entry.folio.booking},
    )
