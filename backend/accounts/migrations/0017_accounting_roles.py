from django.db import migrations

NEW_ROLES = ["Business owner", "Accounting staff"]


def create_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name in NEW_ROLES:
        Group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0016_product")]
    operations = [migrations.RunPython(create_roles, migrations.RunPython.noop)]
