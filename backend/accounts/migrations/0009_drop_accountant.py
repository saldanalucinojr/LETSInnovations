from django.db import migrations


def drop(apps, schema_editor):
    # The Accountant role was never given a dashboard; the final roles are the seven in accounts/roles.py.
    apps.get_model("auth", "Group").objects.filter(name="Accountant").delete()


def restore(apps, schema_editor):
    apps.get_model("auth", "Group").objects.get_or_create(name="Accountant")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0008_more_roles")]
    operations = [migrations.RunPython(drop, restore)]
