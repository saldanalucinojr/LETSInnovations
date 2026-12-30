from django.db import migrations


def merge(apps, schema_editor):
    """The finance officer now does the cashier's work too, so every accounting cashier becomes one."""
    Group = apps.get_model("auth", "Group")
    cashier = Group.objects.filter(name="Accounting cashier").first()
    if cashier:
        officer, _ = Group.objects.get_or_create(name="Finance officer")
        officer.user_set.add(*cashier.user_set.all())
        cashier.delete()


def restore_group(apps, schema_editor):
    """Who was a cashier is not kept, so the group comes back empty."""
    apps.get_model("auth", "Group").objects.get_or_create(name="Accounting cashier")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0019_accounting_admin_role")]
    operations = [migrations.RunPython(merge, restore_group)]
