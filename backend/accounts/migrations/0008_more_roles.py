from django.db import migrations

NEW_ROLES = ["Teacher", "Student", "Parent"]


def create_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name in NEW_ROLES:
        Group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_school_phone")]
    operations = [migrations.RunPython(create_roles, migrations.RunPython.noop)]
