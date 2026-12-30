from django.db import migrations


def add(apps, schema_editor):
    apps.get_model("auth", "Group").objects.get_or_create(name="Payer")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0020_merge_accounting_cashier")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
