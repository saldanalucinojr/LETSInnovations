from django.db import models
from django.db.models import Q

from schools.models import School


class DailyCount(models.Model):
    """How many times something happened on a day, for what no other table remembers. Never says who did it."""

    class Kind(models.TextChoices):
        LOGIN = "login", "Log in"
        DEMO = "demo", "Demo started"
        ERROR = "error", "Server error"

    date = models.DateField()
    kind = models.CharField(max_length=10, choices=Kind.choices)
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.CASCADE, related_name="+")  # log ins only
    address = models.CharField(max_length=200, blank=True, default="")  # errors only: the address pattern, without ids or names
    error = models.CharField(max_length=80, blank=True, default="")  # errors only: its type, without the message
    count = models.PositiveIntegerField(default=0)

    KEEP_DAYS = 365

    class Meta:
        ordering = ["date", "id"]
        constraints = [
            models.UniqueConstraint(fields=["date", "kind", "school", "address", "error"], name="unique_daily_count_of_school"),
            models.UniqueConstraint(fields=["date", "kind", "address", "error"], condition=Q(school__isnull=True), name="unique_daily_count_no_school"),
        ]
