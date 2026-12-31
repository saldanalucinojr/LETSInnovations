from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0022_employee_role"),
    ]

    # Two steps: adding the field with auto_now_add at once would stamp every existing account with today.
    operations = [
        migrations.AddField(model_name="user", name="created_at", field=models.DateTimeField(null=True)),
        migrations.AlterField(model_name="user", name="created_at", field=models.DateTimeField(auto_now_add=True, null=True)),
    ]
