from django.db import migrations


def split_staff_role(apps, schema_editor):
    """"Accounting staff" could open nothing yet. It becomes the cashier, the role with the least access."""
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name="Accounting staff").update(name="Accounting cashier")
    for name in ("Accounting cashier", "Finance officer"):
        Group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0017_accounting_roles")]
    operations = [migrations.RunPython(split_staff_role, migrations.RunPython.noop)]
