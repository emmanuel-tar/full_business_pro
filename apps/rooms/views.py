from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.bookings.models import Booking
from apps.properties.models import Property

from .forms import BulkRoomCreateForm, FloorForm, RoomForm, RoomTypeForm
from .models import ConfigurationAuditLog, Floor, Room, RoomType
from .permissions import can_manage_room_configuration, can_view_room_configuration
from .services import (
    RoomConfigurationError,
    audit_configuration,
    bulk_create_rooms,
    save_room,
)


def _require_configuration_access(user):
    if not can_manage_room_configuration(user):
        raise PermissionDenied


def _paginate(request, queryset, per_page=12):
    return Paginator(queryset, per_page).get_page(request.GET.get('page'))


def _audit_form_save(instance, actor, entity_type, action):
    audit_configuration(
        instance.property,
        actor,
        entity_type,
        instance.pk,
        action,
        changes={
            field.name: str(getattr(instance, field.name))
            for field in instance._meta.fields
            if field.name not in ('id', 'property')
        },
    )


@login_required
def room_overview(request):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    properties = Property.objects.annotate(
        room_count=Count('rooms', distinct=True),
        occupied_count=Count('rooms', filter=Q(rooms__status='occupied'), distinct=True),
        available_count=Count('rooms', filter=Q(rooms__status='available'), distinct=True),
        dirty_count=Count(
            'rooms', filter=Q(rooms__housekeeping_status='dirty'), distinct=True
        ),
        maintenance_count=Count(
            'rooms',
            filter=Q(rooms__maintenance_status__in=('maintenance', 'out_of_order')),
            distinct=True,
        ),
    ).order_by('name')
    return render(
        request,
        'rooms/overview.html',
        {
            'properties': properties,
            'room_types': RoomType.objects.filter(is_active=True).count(),
            'floors': Floor.objects.filter(is_active=True).count(),
            'rooms': Room.objects.filter(is_active=True).count(),
        },
    )


@login_required
def room_types(request):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    property_id = request.GET.get('property', '')
    room_types_queryset = RoomType.objects.select_related('property').annotate(
        room_count=Count('rooms')
    )
    if query:
        room_types_queryset = room_types_queryset.filter(
            Q(name__icontains=query) | Q(code__icontains=query)
        )
    if status:
        room_types_queryset = room_types_queryset.filter(is_active=status == 'active')
    if property_id:
        room_types_queryset = room_types_queryset.filter(property_id=property_id)
    return render(
        request,
        'rooms/types.html',
        {
            'types': _paginate(request, room_types_queryset.order_by('property__name', 'name')),
            'properties': Property.objects.all(),
            'filters': {'q': query, 'status': status, 'property': property_id},
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
def room_type_create(request):
    _require_configuration_access(request.user)
    form = RoomTypeForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        room_type = form.save()
        _audit_form_save(room_type, request.user, 'room_type', 'Room type created')
        messages.success(request, 'Room type created successfully.')
        return redirect('room_type_detail', pk=room_type.pk)
    return render(
        request,
        'rooms/type_form.html',
        {'form': form, 'title': 'Create room type'},
    )


@login_required
def room_type_update(request, pk):
    _require_configuration_access(request.user)
    room_type = get_object_or_404(RoomType.objects.prefetch_related('amenities'), pk=pk)
    if room_type.rooms.exists() and request.POST.get('property'):
        if str(room_type.property_id) != request.POST.get('property'):
            messages.error(
                request,
                'A room type with assigned rooms cannot move to another property.',
            )
            return redirect('room_type_update', pk=pk)
    form = RoomTypeForm(
        request.POST or None,
        request.FILES or None,
        instance=room_type,
    )
    if request.method == 'POST' and form.is_valid():
        room_type = form.save()
        _audit_form_save(room_type, request.user, 'room_type', 'Room type updated')
        messages.success(request, 'Room type updated successfully.')
        return redirect('room_type_detail', pk=room_type.pk)
    return render(
        request,
        'rooms/type_form.html',
        {'form': form, 'title': f'Edit {room_type.name}', 'room_type': room_type},
    )


@login_required
def room_type_detail(request, pk):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    room_type = get_object_or_404(
        RoomType.objects.select_related('property').prefetch_related('amenities'),
        pk=pk,
    )
    rooms = room_type.rooms.select_related('floor').order_by('floor__number', 'number')
    return render(
        request,
        'rooms/type_detail.html',
        {
            'room_type': room_type,
            'rooms': rooms,
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
@require_POST
def room_type_toggle(request, pk):
    _require_configuration_access(request.user)
    room_type = get_object_or_404(RoomType, pk=pk)
    room_type.is_active = not room_type.is_active
    room_type.save(update_fields=['is_active'])
    _audit_form_save(
        room_type,
        request.user,
        'room_type',
        'Room type activated' if room_type.is_active else 'Room type deactivated',
    )
    messages.success(request, 'Room type status updated.')
    return redirect('room_types')


@login_required
def floors(request):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    property_id = request.GET.get('property', '')
    floors_queryset = Floor.objects.select_related('property', 'manager').annotate(
        total_rooms=Count('rooms', distinct=True),
        occupied_rooms=Count(
            'rooms', filter=Q(rooms__status='occupied'), distinct=True
        ),
        available_rooms=Count(
            'rooms', filter=Q(rooms__status='available'), distinct=True
        ),
        dirty_rooms=Count(
            'rooms', filter=Q(rooms__housekeeping_status='dirty'), distinct=True
        ),
        maintenance_rooms=Count(
            'rooms',
            filter=Q(rooms__maintenance_status__in=('maintenance', 'out_of_order')),
            distinct=True,
        ),
    )
    if query:
        floors_queryset = floors_queryset.filter(
            Q(name__icontains=query) | Q(code__icontains=query)
        )
    if status:
        floors_queryset = floors_queryset.filter(is_active=status == 'active')
    if property_id:
        floors_queryset = floors_queryset.filter(property_id=property_id)
    return render(
        request,
        'rooms/floors.html',
        {
            'floors': _paginate(request, floors_queryset.order_by('property__name', 'number')),
            'properties': Property.objects.all(),
            'filters': {'q': query, 'status': status, 'property': property_id},
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
def floor_create(request):
    _require_configuration_access(request.user)
    form = FloorForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        floor = form.save()
        _audit_form_save(floor, request.user, 'floor', 'Floor created')
        messages.success(request, 'Floor created successfully.')
        return redirect('floor_detail', pk=floor.pk)
    return render(request, 'rooms/floor_form.html', {'form': form, 'title': 'Create floor'})


@login_required
def floor_update(request, pk):
    _require_configuration_access(request.user)
    floor = get_object_or_404(Floor, pk=pk)
    if floor.rooms.exists() and request.POST.get('property'):
        if str(floor.property_id) != request.POST.get('property'):
            messages.error(
                request,
                'A floor with assigned rooms cannot move to another property.',
            )
            return redirect('floor_update', pk=pk)
    form = FloorForm(request.POST or None, instance=floor)
    if request.method == 'POST' and form.is_valid():
        floor = form.save()
        _audit_form_save(floor, request.user, 'floor', 'Floor updated')
        messages.success(request, 'Floor updated successfully.')
        return redirect('floor_detail', pk=floor.pk)
    return render(
        request,
        'rooms/floor_form.html',
        {'form': form, 'title': f'Edit {floor.name}', 'floor': floor},
    )


@login_required
def floor_detail(request, pk):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    floor = get_object_or_404(
        Floor.objects.select_related('property', 'manager'), pk=pk
    )
    rooms = floor.rooms.select_related('room_type').order_by('number')
    return render(
        request,
        'rooms/floor_detail.html',
        {
            'floor': floor,
            'rooms': rooms,
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
@require_POST
def floor_toggle(request, pk):
    _require_configuration_access(request.user)
    floor = get_object_or_404(Floor, pk=pk)
    floor.is_active = not floor.is_active
    floor.save(update_fields=['is_active'])
    _audit_form_save(
        floor,
        request.user,
        'floor',
        'Floor activated' if floor.is_active else 'Floor deactivated',
    )
    messages.success(request, 'Floor status updated.')
    return redirect('floors')


@login_required
def room_list(request):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    query = request.GET.get('q', '').strip()
    property_id = request.GET.get('property', '')
    room_type_id = request.GET.get('room_type', '')
    floor_id = request.GET.get('floor', '')
    occupancy = request.GET.get('occupancy', '')
    housekeeping = request.GET.get('housekeeping', '')
    maintenance = request.GET.get('maintenance', '')
    rooms_queryset = Room.objects.select_related(
        'property', 'room_type', 'floor'
    )
    if query:
        rooms_queryset = rooms_queryset.filter(
            Q(number__icontains=query) | Q(name__icontains=query)
        )
    if property_id:
        rooms_queryset = rooms_queryset.filter(property_id=property_id)
    if room_type_id:
        rooms_queryset = rooms_queryset.filter(room_type_id=room_type_id)
    if floor_id:
        rooms_queryset = rooms_queryset.filter(floor_id=floor_id)
    if occupancy:
        rooms_queryset = rooms_queryset.filter(status=occupancy)
    if housekeeping:
        rooms_queryset = rooms_queryset.filter(housekeeping_status=housekeeping)
    if maintenance:
        rooms_queryset = rooms_queryset.filter(maintenance_status=maintenance)
    return render(
        request,
        'rooms/list.html',
        {
            'rooms': _paginate(request, rooms_queryset.order_by(
                'property__name', 'floor__number', 'number'
            ), 20),
            'properties': Property.objects.all(),
            'room_types': RoomType.objects.all(),
            'floors': Floor.objects.all(),
            'occupancy_choices': Room.STATUS,
            'housekeeping_choices': Room.HOUSEKEEPING_STATUS,
            'maintenance_choices': Room.MAINTENANCE_STATUS,
            'filters': {
                'q': query,
                'property': property_id,
                'room_type': room_type_id,
                'floor': floor_id,
                'occupancy': occupancy,
                'housekeeping': housekeeping,
                'maintenance': maintenance,
            },
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
def room_create(request):
    _require_configuration_access(request.user)
    form = RoomForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        room = form.save(commit=False)
        try:
            save_room(
                room,
                request.user,
                property_obj=form.cleaned_data['property'],
                floor=form.cleaned_data['floor'],
                room_type=form.cleaned_data['room_type'],
                cleaned_data=form.cleaned_data,
            )
        except RoomConfigurationError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, 'Room created successfully.')
            return redirect('room_detail', pk=room.pk)
    return render(
        request,
        'rooms/form.html',
        {'form': form, 'title': 'Create room'},
    )


@login_required
def room_update(request, pk):
    _require_configuration_access(request.user)
    room = get_object_or_404(Room.objects.prefetch_related('amenities'), pk=pk)
    form = RoomForm(request.POST or None, request.FILES or None, instance=room)
    if request.method == 'POST' and form.is_valid():
        try:
            save_room(
                room,
                request.user,
                property_obj=form.cleaned_data['property'],
                floor=form.cleaned_data['floor'],
                room_type=form.cleaned_data['room_type'],
                cleaned_data=form.cleaned_data,
            )
        except RoomConfigurationError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, 'Room updated successfully.')
            return redirect('room_detail', pk=room.pk)
    return render(
        request,
        'rooms/form.html',
        {'form': form, 'title': f'Edit room {room.number}', 'room': room},
    )


@login_required
def room_detail(request, pk):
    if not can_view_room_configuration(request.user):
        raise PermissionDenied
    room = get_object_or_404(
        Room.objects.select_related(
            'property', 'room_type', 'floor'
        ).prefetch_related('amenities'),
        pk=pk,
    )
    active_booking = Booking.objects.filter(
        room=room, status__in=('confirmed', 'checked_in')
    ).select_related('guest').order_by('check_in').first()
    return render(
        request,
        'rooms/detail.html',
        {
            'room': room,
            'active_booking': active_booking,
            'history': room.status_history.select_related('changed_by')[:20],
            'configuration_history': ConfigurationAuditLog.objects.filter(
                property=room.property,
                entity_type='room',
                entity_id=room.pk,
            )[:20],
            'can_manage': can_manage_room_configuration(request.user),
        },
    )


@login_required
@require_POST
def room_toggle(request, pk):
    _require_configuration_access(request.user)
    room = get_object_or_404(Room, pk=pk)
    if room.is_active:
        from .services import active_reservation_exists
        if active_reservation_exists(room):
            messages.error(
                request,
                'A room with an active or confirmed reservation cannot be deactivated.',
            )
            return redirect('room_detail', pk=room.pk)
    room.is_active = not room.is_active
    room.save(update_fields=['is_active'])
    audit_configuration(
        room.property,
        request.user,
        'room',
        room.pk,
        'Room activated' if room.is_active else 'Room deactivated',
    )
    messages.success(request, 'Room status updated.')
    return redirect('room_detail', pk=room.pk)


@login_required
def bulk_room_create(request):
    _require_configuration_access(request.user)
    form = BulkRoomCreateForm(request.POST or None)
    generated_numbers = []
    duplicate_numbers = []
    if request.method == 'POST' and form.is_valid():
        generated_numbers = form.generated_numbers()
        duplicate_numbers = sorted(
            set(generated_numbers).intersection(
                Room.objects.filter(
                    property=form.cleaned_data['property'],
                    number__in=generated_numbers,
                ).values_list('number', flat=True)
            )
        )
        if request.POST.get('confirm') == '1':
            if duplicate_numbers:
                form.add_error(None, 'Resolve duplicate room numbers before saving.')
            else:
                try:
                    with transaction.atomic():
                        bulk_create_rooms(
                            property_obj=form.cleaned_data['property'],
                            floor=form.cleaned_data['floor'],
                            room_type=form.cleaned_data['room_type'],
                            numbers=generated_numbers,
                            actor=request.user,
                        )
                except RoomConfigurationError as error:
                    form.add_error(None, str(error))
                else:
                    messages.success(
                        request,
                        f'{len(generated_numbers)} rooms created successfully.',
                    )
                    return redirect('room_list')
    return render(
        request,
        'rooms/bulk_create.html',
        {
            'form': form,
            'generated_numbers': generated_numbers,
            'duplicate_numbers': duplicate_numbers,
            'previewed': bool(generated_numbers),
        },
    )
