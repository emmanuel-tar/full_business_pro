from django.db import migrations

def add_categories(apps, schema_editor):
    Category = apps.get_model('finance', 'ExpenseCategory')
    for name in ['Utilities','Staff Welfare','Repairs & Maintenance','Housekeeping Supplies','Food & Beverage','Fuel & Generator','Administration','Marketing','Security','Other']:
        Category.objects.get_or_create(name=name)

def remove_categories(apps, schema_editor):
    Category = apps.get_model('finance', 'ExpenseCategory')
    Category.objects.filter(name__in=['Utilities','Staff Welfare','Repairs & Maintenance','Housekeeping Supplies','Food & Beverage','Fuel & Generator','Administration','Marketing','Security','Other']).delete()

class Migration(migrations.Migration):
    dependencies = [('finance','0001_initial')]
    operations = [migrations.RunPython(add_categories, remove_categories)]
