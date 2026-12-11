from django.db import migrations


def split_room_statuses(apps, schema_editor):
    Room = apps.get_model('rooms', 'Room')
    status_map = {
        'dirty': ('available', 'dirty'),
        'cleaning': ('available', 'cleaning'),
        'maintenance': ('out_of_order', 'clean'),
        'out_of_service': ('out_of_order', 'clean'),
    }
    for room in Room.objects.all().iterator():
        occupancy, housekeeping = status_map.get(
            room.status, (room.status, 'clean')
        )
        Room.objects.filter(pk=room.pk).update(
            status=occupancy,
            housekeeping_status=housekeeping,
        )


class Migration(migrations.Migration):
    dependencies = [
        ('rooms', '0002_room_amenities_room_housekeeping_status_and_more'),
    ]

    operations = [
        migrations.RunPython(split_room_statuses, migrations.RunPython.noop),
    ]
