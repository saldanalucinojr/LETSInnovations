from django.db import migrations


def copy_to_lines(apps, schema_editor):
    Payment = apps.get_model("cashier", "Payment")
    PaymentLine = apps.get_model("cashier", "PaymentLine")
    PaymentLine.objects.bulk_create(
        [PaymentLine(payment_id=p.pk, category=p.category, amount=p.amount) for p in Payment.objects.all()]
    )


def copy_back(apps, schema_editor):
    Payment = apps.get_model("cashier", "Payment")
    for p in Payment.objects.all():
        line = p.lines.first()
        p.category = line.category if line else "Other"
        p.save(update_fields=["category"])


class Migration(migrations.Migration):
    dependencies = [("cashier", "0002_paymentline")]
    operations = [migrations.RunPython(copy_to_lines, copy_back)]
