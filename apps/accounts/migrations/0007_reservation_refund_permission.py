from django.db import migrations


def seed_refund_permission(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    Role = apps.get_model('accounts', 'Role')
    database = schema_editor.connection.alias
    permission, _ = Permission.objects.using(database).get_or_create(
        code='finance.process_refund',
        defaults={
            'module': 'finance',
            'name': 'Process reservation refunds',
        },
    )
    for role in Role.objects.using(database).filter(
        code__in=('hotel-manager', 'front-office-manager'),
        is_template=True,
    ):
        role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0006_reservation_permissions'),
    ]

    operations = [
        migrations.RunPython(
            seed_refund_permission,
            migrations.RunPython.noop,
        ),
    ]
