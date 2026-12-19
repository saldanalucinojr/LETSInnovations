from django.db import migrations

# Roles live in the database as Django Groups. Copied here so the migration never changes if app code does.
ROLE_NAMES = ["School admin", "Accountant", "Registrar", "Cashier"]


def create_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name in ROLE_NAMES:
        Group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(create_roles, migrations.RunPython.noop)]
