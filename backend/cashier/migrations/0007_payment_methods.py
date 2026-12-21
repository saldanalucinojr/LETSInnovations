from django.db import migrations, models


def mobile_to_ewallet(apps, schema_editor):
    apps.get_model("cashier", "Payment").objects.filter(method="Mobile money").update(method="E-Wallet")


class Migration(migrations.Migration):

    dependencies = [("cashier", "0006_student_section")]

    operations = [
        migrations.AlterField(
            model_name="payment",
            name="method",
            field=models.CharField(
                choices=[("Cash", "Cash"), ("GCash", "Gcash"), ("Maya", "Maya"), ("Bank transfer", "Bank"),
                         ("E-Wallet", "Ewallet"), ("Card", "Card")],
                default="Cash", max_length=20),
        ),
        migrations.RunPython(mobile_to_ewallet, migrations.RunPython.noop),
    ]
