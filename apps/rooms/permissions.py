CONFIGURATION_ROLES = ('super_admin', 'manager')


def is_administrator(user):
    return user.is_superuser or user.role == 'super_admin'


def can_manage_room_configuration(user):
    return user.is_superuser or user.role in CONFIGURATION_ROLES


def can_view_room_configuration(user):
    return user.is_authenticated


def can_update_operational_room(user):
    return user.is_superuser or user.role in (
        'super_admin',
        'manager',
        'front_desk_manager',
        'receptionist',
        'housekeeping',
        'housekeeping_supervisor',
        'maintenance',
    )
