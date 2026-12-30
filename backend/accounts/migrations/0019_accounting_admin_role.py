from django.db import migrations


def rename(old, new):
    """The group keeps its members, so nobody loses access."""
    return lambda apps, schema_editor: apps.get_model("auth", "Group").objects.filter(name=old).update(name=new)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0018_accounting_cashier_and_finance_officer")]
    operations = [migrations.RunPython(rename("Business owner", "Accounting admin"), rename("Accounting admin", "Business owner"))]
