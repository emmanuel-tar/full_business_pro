from apps.rooms.permissions import can_manage_room_configuration


MANAGER_ROLES = ('super_admin', 'manager')


def is_manager(user):
    return (
        user.is_superuser
        or user.role in MANAGER_ROLES
        or user.has_permission_code('system.manage_roles')
    )


def can_view_room_rack(user):
    return user.is_authenticated


def can_manage_reservations(user):
    return (
        is_manager(user)
        or user.role in ('front_desk_manager', 'receptionist')
        or user.has_permission_code('reservations.create')
        or user.has_permission_code('reservations.edit')
    )


def can_manage_housekeeping(user):
    return (
        is_manager(user)
        or user.role in ('housekeeping', 'housekeeping_supervisor')
        or user.has_permission_code('housekeeping.assign')
        or user.has_permission_code('housekeeping.start')
        or user.has_permission_code('housekeeping.complete')
    )


def can_inspect_room(user):
    return (
        is_manager(user)
        or user.role == 'housekeeping_supervisor'
        or user.has_permission_code('housekeeping.approve')
        or user.has_permission_code('housekeeping.inspect')
    )


def can_manage_maintenance(user):
    return (
        is_manager(user)
        or user.role == 'maintenance'
        or user.has_permission_code('room_rack.update_status')
    )


def can_manage_room_configuration(user):
    return is_manager(user) or user.is_superuser
