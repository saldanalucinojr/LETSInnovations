from django.conf import settings
from django.db import models
from django.utils import timezone


class Announcement(models.Model):
    """A notice from the platform to the staff of every school, in both products. It belongs to no school."""

    class Kind(models.TextChoices):
        MAINTENANCE = "maintenance", "Maintenance"
        FEATURE = "feature", "New feature"
        GENERAL = "general", "General"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=120)
    message = models.TextField(max_length=2000)
    important = models.BooleanField(default=False)  # also a strip at the top of every page
    starts_at = models.DateTimeField(null=True, blank=True)  # of the maintenance; other kinds have no time
    ends_at = models.DateTimeField(null=True, blank=True)
    show_until = models.DateField()  # the last day it shows
    ended_at = models.DateTimeField(null=True, blank=True)  # taken down early
    posted_at = models.DateTimeField(default=timezone.now)  # moves forward when the staff are notified again

    class Meta:
        ordering = ["-posted_at", "-id"]

    @property
    def showing(self):
        return self.ended_at is None and self.show_until >= timezone.localdate()


class AnnouncementRead(models.Model):
    """That one person has opened, or closed, one announcement."""

    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"], name="unique_read_of_announcement")]
