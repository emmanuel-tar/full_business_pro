from apps.rooms.permissions import can_manage_room_configuration


MANAGER_ROLES = ('super_admin', 'manager')


def is_manager(user):
    return user.is_superuser or user.role in MANAGER_ROLES


def can_view_room_rack(user):
    return user.is_authenticated


def can_manage_reservations(user):
    return is_manager(user) or user.role in ('front_desk_manager', 'receptionist')


def can_manage_housekeeping(user):
    return is_manager(user) or user.role in ('housekeeping', 'housekeeping_supervisor')


def can_inspect_room(user):
    return is_manager(user) or user.role == 'housekeeping_supervisor'


def can_manage_maintenance(user):
    return is_manager(user) or user.role == 'maintenance'


def can_manage_room_configuration(user):
    return is_manager(user) or user.is_superuser
