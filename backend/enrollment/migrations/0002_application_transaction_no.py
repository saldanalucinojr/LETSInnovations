import secrets

from django.db import migrations, models


def number_existing(apps, schema_editor):
    Application = apps.get_model("enrollment", "Application")
    used = set()
    for a in Application.objects.filter(transaction_no=""):
        while not a.transaction_no or a.transaction_no in used:
            a.transaction_no = str(100000 + secrets.randbelow(900000))
        used.add(a.transaction_no)
        a.save(update_fields=["transaction_no"])


class Migration(migrations.Migration):
    dependencies = [("enrollment", "0001_initial"), ("schools", "0005_school_slug_registration_open")]

    operations = [
        migrations.AddField("application", "transaction_no", models.CharField(default="", editable=False, max_length=6), preserve_default=False),
        migrations.RunPython(number_existing, migrations.RunPython.noop),
        migrations.AddConstraint("application", models.UniqueConstraint(fields=["school", "transaction_no"], name="unique_transaction_no_per_school")),
    ]
