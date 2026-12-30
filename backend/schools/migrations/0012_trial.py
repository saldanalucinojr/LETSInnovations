from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def start_trials(apps, schema_editor):
    """Accounting clients already on Trial get their 30 days from today, not from when they registered."""
    School = apps.get_model("schools", "School")
    School.objects.filter(product="Accounting", plan="Trial").update(trial_ends_on=timezone.localdate() + timedelta(days=30))


class Migration(migrations.Migration):
    dependencies = [("schools", "0011_employee_registration_open")]

    operations = [
        migrations.AddField("school", "trial_ends_on", models.DateField(blank=True, null=True)),
        migrations.AddField("school", "upgrade_requested_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("school", "unseen", models.BooleanField(db_default=False, default=False)),
        migrations.RunPython(start_trials, migrations.RunPython.noop),
    ]
