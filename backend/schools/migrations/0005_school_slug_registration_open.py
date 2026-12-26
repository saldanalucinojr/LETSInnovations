from django.db import migrations, models
from django.utils.text import slugify


def fill_slugs(apps, schema_editor):
    School = apps.get_model("schools", "School")
    used = set()
    for school in School.objects.order_by("id"):
        base = slugify(school.name)[:70] or "school"
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        School.objects.filter(pk=school.pk).update(slug=slug)


class Migration(migrations.Migration):

    dependencies = [("schools", "0004_school_phone")]

    operations = [
        migrations.AddField("school", "registration_open", models.BooleanField(default=False)),
        migrations.AddField("school", "slug", models.SlugField(max_length=80, null=True, editable=False, db_index=False)),
        migrations.RunPython(fill_slugs, migrations.RunPython.noop),
        migrations.AlterField("school", "slug", models.SlugField(max_length=80, unique=True, editable=False)),
    ]
