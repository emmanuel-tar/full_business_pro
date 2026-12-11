import re

from django.db import migrations, models
import django.db.models.deletion


AMENITIES = [
    ('Air conditioning', 'fa-snowflake'),
    ('Television', 'fa-tv'),
    ('Wi-Fi', 'fa-wifi'),
    ('Refrigerator', 'fa-box'),
    ('Mini bar', 'fa-wine-bottle'),
    ('Telephone', 'fa-phone'),
    ('Safe deposit box', 'fa-lock'),
    ('Bathtub', 'fa-bath'),
    ('Shower', 'fa-shower'),
    ('Balcony', 'fa-building'),
    ('Work desk', 'fa-desktop'),
    ('Wardrobe', 'fa-shirt'),
    ('Complimentary breakfast', 'fa-utensils'),
]


def normalize_code(value, fallback):
    code = re.sub(r'[^A-Za-z0-9]+', '-', (value or '').strip()).strip('-').upper()
    return code or fallback


def migrate_room_configuration(apps, schema_editor):
    Property = apps.get_model('properties', 'Property')
    Amenity = apps.get_model('rooms', 'Amenity')
    Floor = apps.get_model('rooms', 'Floor')
    RoomType = apps.get_model('rooms', 'RoomType')
    Room = apps.get_model('rooms', 'Room')

    property_obj = Property.objects.first()
    if property_obj is None:
        property_obj = Property.objects.create(name='Main Property')

    for name, icon in AMENITIES:
        Amenity.objects.get_or_create(name=name, defaults={'icon': icon})

    room_types = RoomType.objects.all()
    for room_type in room_types.iterator():
        RoomType.objects.filter(pk=room_type.pk).update(
            property_id=property_obj.pk,
            code=f'RT-{room_type.pk}',
        )

    floor_cache = {}
    for room in Room.objects.all().iterator():
        label = (room.floor_label or '').strip()
        if label:
            try:
                number = int(re.search(r'-?\d+', label).group())
            except (AttributeError, ValueError):
                number = 0
            code = normalize_code(label, f'F-{room.pk}')
            floor = floor_cache.get((number, code))
            if floor is None:
                floor, _ = Floor.objects.get_or_create(
                    property_id=property_obj.pk,
                    number=number,
                    defaults={'name': label, 'code': code},
                )
                floor_cache[(number, code)] = floor
        else:
            floor, _ = Floor.objects.get_or_create(
                property_id=property_obj.pk,
                number=0,
                defaults={'name': 'Unassigned', 'code': 'UNASSIGNED'},
            )
        Room.objects.filter(pk=room.pk).update(
            property_id=property_obj.pk,
            floor_id=floor.pk,
        )

        legacy_amenities = (room.amenities_legacy or '').strip()
        if legacy_amenities:
            names = [part.strip() for part in re.split(r'[,;|]', legacy_amenities) if part.strip()]
            for name in names:
                amenity, _ = Amenity.objects.get_or_create(name=name)
                room.amenities.add(amenity)


class Migration(migrations.Migration):
    dependencies = [
        ('rooms', '0005_amenity_configurationauditlog_floor_and_more'),
    ]

    operations = [
        migrations.RunPython(migrate_room_configuration, migrations.RunPython.noop),
        migrations.RemoveField(model_name='room', name='amenities_legacy'),
        migrations.RemoveField(model_name='room', name='floor_label'),
        migrations.AlterField(
            model_name='roomtype',
            name='code',
            field=models.CharField(max_length=20),
        ),
        migrations.AlterField(
            model_name='roomtype',
            name='property',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='room_types',
                to='properties.property',
            ),
        ),
        migrations.AlterField(
            model_name='room',
            name='property',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='rooms',
                to='properties.property',
            ),
        ),
        migrations.AlterField(
            model_name='room',
            name='floor',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='rooms',
                to='rooms.floor',
            ),
        ),
        migrations.AlterField(
            model_name='floor',
            name='code',
            field=models.CharField(max_length=20),
        ),
    ]
