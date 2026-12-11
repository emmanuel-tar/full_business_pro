from django.db import migrations


def copy_room_audit_logs(apps, schema_editor):
    RoomAuditLog = apps.get_model('rooms', 'RoomAuditLog')
    RoomStatusLog = apps.get_model('frontdesk', 'RoomStatusLog')
    for log in RoomAuditLog.objects.all().iterator():
        RoomStatusLog.objects.create(
            room_id=log.room_id,
            changed_by_id=log.actor_id,
            action=log.action,
            old_status=log.previous_occupancy,
            new_status=log.new_occupancy,
            previous_housekeeping=log.previous_housekeeping,
            new_housekeeping=log.new_housekeeping,
            reason=log.notes,
            created_at=log.created_at,
        )


class Migration(migrations.Migration):
    dependencies = [
        ('frontdesk', '0002_alter_roomstatuslog_options_roomstatuslog_action_and_more'),
        ('rooms', '0003_split_room_statuses'),
    ]

    operations = [
        migrations.RunPython(copy_room_audit_logs, migrations.RunPython.noop),
    ]
