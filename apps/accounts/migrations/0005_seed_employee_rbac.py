from datetime import date

from django.db import migrations


PERMISSIONS = [
    ('rooms', 'rooms.view', 'View rooms'),
    ('rooms', 'rooms.create', 'Create rooms'),
    ('rooms', 'rooms.edit', 'Edit rooms'),
    ('rooms', 'rooms.deactivate', 'Deactivate rooms'),
    ('rooms', 'rooms.manage_types', 'Manage room types'),
    ('rooms', 'rooms.manage_floors', 'Manage floors'),
    ('rooms', 'rooms.change_rates', 'Change room rates'),
    ('room_rack', 'room_rack.view', 'View room rack'),
    ('room_rack', 'room_rack.view_details', 'View room details'),
    ('room_rack', 'room_rack.update_status', 'Update room statuses'),
    ('room_rack', 'room_rack.assign_housekeeping', 'Assign housekeeping'),
    ('room_rack', 'room_rack.view_history', 'View room history'),
    ('reservations', 'reservations.view', 'View reservations'),
    ('reservations', 'reservations.create', 'Create reservations'),
    ('reservations', 'reservations.edit', 'Edit reservations'),
    ('reservations', 'reservations.cancel', 'Cancel reservations'),
    ('reservations', 'reservations.approve', 'Approve reservations'),
    ('reservations', 'reservations.change_rates', 'Modify booking rates'),
    ('reservations', 'reservations.view_guests', 'View guest information'),
    ('front_desk', 'front_desk.check_in', 'Check in'),
    ('front_desk', 'front_desk.check_out', 'Check out'),
    ('front_desk', 'front_desk.transfer', 'Transfer rooms'),
    ('front_desk', 'front_desk.extend_stay', 'Extend stays'),
    ('front_desk', 'front_desk.view_folio', 'View guest folios'),
    ('front_desk', 'front_desk.apply_discount', 'Apply discounts'),
    ('front_desk', 'front_desk.adjust', 'Process adjustments'),
    ('housekeeping', 'housekeeping.view_dashboard', 'View housekeeping dashboard'),
    ('housekeeping', 'housekeeping.view_tasks', 'View assigned tasks'),
    ('housekeeping', 'housekeeping.assign', 'Assign tasks'),
    ('housekeeping', 'housekeeping.start', 'Start cleaning'),
    ('housekeeping', 'housekeeping.complete', 'Complete cleaning'),
    ('housekeeping', 'housekeeping.inspect', 'Inspect rooms'),
    ('housekeeping', 'housekeeping.approve', 'Approve inspected rooms'),
    ('finance', 'finance.view_dashboard', 'View financial dashboard'),
    ('finance', 'finance.view_revenue', 'View revenue'),
    ('finance', 'finance.record_expense', 'Record expenses'),
    ('finance', 'finance.process_payment', 'Process payments'),
    ('finance', 'finance.process_refund', 'Process refunds'),
    ('finance', 'finance.view_reports', 'View financial reports'),
    ('finance', 'finance.export_reports', 'Export financial reports'),
    ('inventory', 'inventory.view', 'View inventory'),
    ('inventory', 'inventory.create_items', 'Create stock items'),
    ('inventory', 'inventory.record_movements', 'Record stock movements'),
    ('inventory', 'inventory.manage_purchases', 'Manage purchases'),
    ('inventory', 'inventory.approve_purchase', 'Approve purchase orders'),
    ('inventory', 'inventory.adjust', 'Perform stock adjustments'),
    ('employees', 'employees.view', 'View employees'),
    ('employees', 'employees.create', 'Create employees'),
    ('employees', 'employees.edit', 'Edit employees'),
    ('employees', 'employees.deactivate', 'Deactivate employees'),
    ('employees', 'employees.manage_departments', 'Manage departments'),
    ('employees', 'employees.manage_positions', 'Manage job positions'),
    ('employees', 'employees.assign_roles', 'Assign roles'),
    ('employees', 'employees.manage_permissions', 'Manage permissions'),
    ('reports', 'reports.operational', 'View operational reports'),
    ('reports', 'reports.financial', 'View financial reports'),
    ('reports', 'reports.export', 'Export reports'),
    ('reports', 'reports.audit', 'View audit reports'),
    ('system', 'system.view_settings', 'View settings'),
    ('system', 'system.edit_settings', 'Edit hotel settings'),
    ('system', 'system.manage_integrations', 'Manage integrations'),
    ('system', 'system.manage_users', 'Manage system users'),
    ('system', 'system.manage_roles', 'Manage roles and permissions'),
]


ROLE_PERMISSIONS = {
    'super-administrator': [code for _, code, _ in PERMISSIONS],
    'general-manager': [code for _, code, _ in PERMISSIONS if code != 'system.manage_integrations'],
    'hotel-manager': [code for _, code, _ in PERMISSIONS if not code.startswith('system.')],
    'front-office-manager': [
        code for module, code, _ in PERMISSIONS
        if module in ('room_rack', 'reservations', 'front_desk', 'employees')
        and code in (
            'room_rack.view', 'room_rack.view_details', 'room_rack.view_history',
            'reservations.view', 'reservations.create', 'reservations.edit',
            'reservations.approve', 'reservations.view_guests',
            'front_desk.check_in', 'front_desk.check_out',
            'front_desk.transfer', 'front_desk.extend_stay',
            'front_desk.view_folio', 'employees.view',
        )
    ],
    'receptionist': [
        'room_rack.view', 'room_rack.view_details',
        'reservations.view', 'reservations.create', 'reservations.edit',
        'reservations.view_guests',
        'front_desk.check_in', 'front_desk.check_out',
        'front_desk.transfer', 'front_desk.extend_stay',
        'front_desk.view_folio',
    ],
    'housekeeping-supervisor': [
        'room_rack.view', 'room_rack.view_details', 'room_rack.assign_housekeeping',
        'housekeeping.view_dashboard', 'housekeeping.view_tasks',
        'housekeeping.assign', 'housekeeping.inspect', 'housekeeping.approve',
    ],
    'housekeeper': [
        'room_rack.view', 'room_rack.view_details',
        'housekeeping.view_dashboard', 'housekeeping.view_tasks',
        'housekeeping.start', 'housekeeping.complete',
    ],
    'accountant': [
        'finance.view_dashboard', 'finance.view_revenue',
        'finance.record_expense', 'finance.process_payment',
        'finance.view_reports', 'finance.export_reports',
        'reports.financial', 'reports.export',
    ],
    'cashier': [
        'finance.view_dashboard', 'finance.process_payment',
        'front_desk.view_folio',
    ],
    'maintenance-officer': [
        'rooms.view', 'room_rack.view', 'room_rack.view_details',
        'room_rack.update_status',
    ],
    'hr-manager': [
        'employees.view', 'employees.create', 'employees.edit',
        'employees.deactivate', 'employees.manage_departments',
        'employees.manage_positions', 'employees.assign_roles',
        'reports.operational',
    ],
    'it-administrator': [
        'employees.view', 'employees.assign_roles',
        'system.view_settings', 'system.manage_users',
        'system.manage_roles',
    ],
    'auditor': [
        'reports.operational', 'reports.financial', 'reports.export',
        'reports.audit',
    ],
}


ROLE_TEMPLATES = [
    ('Super Administrator', 'super-administrator', 'Full system administration'),
    ('General Manager', 'general-manager', 'Enterprise hotel management'),
    ('Hotel Manager', 'hotel-manager', 'Operational hotel management'),
    ('Front Office Manager', 'front-office-manager', 'Front office operations'),
    ('Receptionist', 'receptionist', 'Guest service and reservations'),
    ('Housekeeping Supervisor', 'housekeeping-supervisor', 'Housekeeping supervision'),
    ('Housekeeper', 'housekeeper', 'Room cleaning operations'),
    ('Restaurant Manager', 'restaurant-manager', 'Restaurant operations'),
    ('Waiter', 'waiter', 'Food and beverage service'),
    ('Chef', 'chef', 'Kitchen operations'),
    ('Accountant', 'accountant', 'Accounting and financial reporting'),
    ('Cashier', 'cashier', 'Payment processing'),
    ('Storekeeper', 'storekeeper', 'Inventory operations'),
    ('Maintenance Officer', 'maintenance-officer', 'Maintenance operations'),
    ('HR Manager', 'hr-manager', 'Human resources administration'),
    ('IT Administrator', 'it-administrator', 'System and access administration'),
    ('Auditor', 'auditor', 'Read-only operational and audit reporting'),
]


def seed(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    Role = apps.get_model('accounts', 'Role')
    User = apps.get_model('accounts', 'User')
    Property = apps.get_model('properties', 'Property')
    Department = apps.get_model('accounts', 'Department')
    JobPosition = apps.get_model('accounts', 'JobPosition')
    Employee = apps.get_model('accounts', 'Employee')
    PropertyAccess = apps.get_model('accounts', 'PropertyAccess')

    permission_objects = {}
    for module, code, name in PERMISSIONS:
        permission, _ = Permission.objects.get_or_create(
            code=code,
            defaults={'module': module, 'name': name},
        )
        permission_objects[code] = permission

    creator = User.objects.filter(is_superuser=True).first() or User.objects.first()
    if creator:
        for name, code, description in ROLE_TEMPLATES:
            role, _ = Role.objects.get_or_create(
                property=None,
                code=code,
                defaults={
                    'name': name,
                    'description': description,
                    'is_template': True,
                    'created_by_id': creator.pk,
                },
            )
            role.permissions.set(
                permission_objects[permission_code]
                for permission_code in ROLE_PERMISSIONS.get(code, [])
            )

    property_obj = Property.objects.first()
    if property_obj is None:
        property_obj = Property.objects.create(name='Main Property')

    department, _ = Department.objects.get_or_create(
        property=property_obj,
        code='UNASSIGNED',
        defaults={'name': 'Unassigned'},
    )
    position, _ = JobPosition.objects.get_or_create(
        department=department,
        code='STAFF',
        defaults={'name': 'Staff'},
    )

    for user in User.objects.filter(employee_profile__isnull=True).iterator():
        employee = Employee.objects.create(
            user_id=user.pk,
            employee_id=f'EMP-{user.pk:06d}',
            department=department,
            position=position,
            property=property_obj,
            start_date=date.today(),
            employment_status='active' if user.is_active else 'inactive',
            created_by_id=user.pk,
        )
        PropertyAccess.objects.create(employee=employee, property=property_obj)


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0004_permission_user_account_status_and_more'),
        ('properties', '0002_rename_hotel_property'),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
