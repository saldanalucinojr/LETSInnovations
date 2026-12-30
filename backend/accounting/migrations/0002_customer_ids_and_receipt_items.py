import django.db.models.deletion
from django.db import migrations, models
from django.db.models import OuterRef, Subquery
from django.db.models.functions import Lower


def give_ids(apps, schema_editor):
    """Everyone already on file is a customer: number them per business, in the order they were added."""
    Customer = apps.get_model("accounting", "Customer")
    last = {}
    for customer in Customer.objects.order_by("id"):
        last[customer.school_id] = last.get(customer.school_id, 0) + 1
        customer.code = f"C-{last[customer.school_id]:06d}"
        customer.save(update_fields=["code"])


def link_receipts(apps, schema_editor):
    Invoice, Receipt = apps.get_model("accounting", "Invoice"), apps.get_model("accounting", "Receipt")
    Receipt.objects.filter(invoice__isnull=False).update(customer=Subquery(Invoice.objects.filter(pk=OuterRef("invoice")).values("customer")))


class Migration(migrations.Migration):
    dependencies = [("accounting", "0001_initial")]

    operations = [
        migrations.AlterModelOptions(name="customer", options={"ordering": ["name", "id"]}),
        migrations.AddField("customer", "kind", models.CharField(choices=[("Customer", "Customer"), ("Student", "Student")], default="Customer", max_length=10)),
        migrations.AddField("customer", "code", models.CharField(blank=True, default="", max_length=20), preserve_default=False),
        migrations.RunPython(give_ids, migrations.RunPython.noop),
        migrations.AddConstraint("customer", models.UniqueConstraint("school", Lower("code"), name="unique_customer_code_per_school")),
        migrations.AddField("receipt", "customer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounting.customer")),
        migrations.CreateModel(
            name="ReceiptLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("description", models.CharField(max_length=200)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("receipt", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="accounting.receipt")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.RunPython(link_receipts, migrations.RunPython.noop),
    ]
