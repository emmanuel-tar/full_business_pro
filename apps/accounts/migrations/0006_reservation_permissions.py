from django.db import migrations


PERMISSIONS = [
    ('reservations', 'reservations.no_show', 'Process no-show reservations'),
    ('reservations', 'reservations.manage_corporate', 'Manage corporate bookings'),
]


def seed_reservation_permissions(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    Role = apps.get_model('accounts', 'Role')
    for module, code, name in PERMISSIONS:
        permission, _ = Permission.objects.using(schema_editor.connection.alias).get_or_create(
            code=code,
            defaults={'module': module, 'name': name},
        )
        if code == 'reservations.no_show':
            role_codes = ('front-office-manager',)
        else:
            role_codes = ('front-office-manager', 'hotel-manager')
        for role in Role.objects.using(schema_editor.connection.alias).filter(
            code__in=role_codes,
            is_template=True,
        ):
            role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0005_seed_employee_rbac'),
    ]

    operations = [
        migrations.RunPython(
            seed_reservation_permissions,
            migrations.RunPython.noop,
        ),
    ]
