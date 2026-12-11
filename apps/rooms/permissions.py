CONFIGURATION_ROLES = ('super_admin', 'manager')


def is_administrator(user):
    return user.is_superuser or user.role == 'super_admin' or user.has_permission_code(
        'system.manage_roles'
    )


def can_manage_room_configuration(user):
    return (
        user.is_superuser
        or user.role in CONFIGURATION_ROLES
        or user.has_permission_code('rooms.manage_types')
        or user.has_permission_code('rooms.manage_floors')
    )


def can_view_room_configuration(user):
    return user.is_authenticated and (
        user.has_permission_code('rooms.view')
        or can_manage_room_configuration(user)
        or user.role in (
            'front_desk_manager',
            'receptionist',
            'housekeeping',
            'housekeeping_supervisor',
            'maintenance',
        )
    )


def can_update_operational_room(user):
    return (
        user.is_superuser
        or user.role in (
            'super_admin',
            'manager',
            'front_desk_manager',
            'receptionist',
            'housekeeping',
            'housekeeping_supervisor',
            'maintenance',
        )
        or user.has_permission_code('room_rack.update_status')
    )
