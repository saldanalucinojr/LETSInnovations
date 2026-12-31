from django.conf import settings
from django.db import models
from django.utils import timezone

from schools.models import School


class Notice(models.Model):
    """What an announcement of the platform and one of a school have in common."""

    title = models.CharField(max_length=120)
    message = models.TextField(max_length=2000)
    important = models.BooleanField(default=False)  # also a strip at the top of every page
    show_until = models.DateField()  # the last day it shows
    ended_at = models.DateTimeField(null=True, blank=True)  # taken down early
    posted_at = models.DateTimeField(default=timezone.now)  # moves forward when the readers are notified again

    class Meta:
        abstract = True
        ordering = ["-posted_at", "-id"]

    @property
    def showing(self):
        return self.ended_at is None and self.show_until >= timezone.localdate()


class Announcement(Notice):
    """A notice from the platform to the staff of every school, in both products. It belongs to no school."""

    class Kind(models.TextChoices):
        MAINTENANCE = "maintenance", "Maintenance"
        FEATURE = "feature", "New feature"
        GENERAL = "general", "General"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    starts_at = models.DateTimeField(null=True, blank=True)  # of the maintenance; other kinds have no time
    ends_at = models.DateTimeField(null=True, blank=True)


class AnnouncementRead(models.Model):
    """That one person has opened, or closed, one announcement."""

    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"], name="unique_read_of_announcement")]


class SchoolAnnouncement(Notice):
    """A notice from a school admin to the chosen groups of their own school."""

    class Kind(models.TextChoices):
        GENERAL = "general", "General"
        EVENT = "event", "Event"
        NO_CLASSES = "no_classes", "No classes"
        REMINDER = "reminder", "Reminder"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    for_teachers = models.BooleanField(default=False)
    for_office = models.BooleanField(default=False)  # the registrar and the cashier
    for_students = models.BooleanField(default=False)
    for_parents = models.BooleanField(default=False)
    first_day = models.DateField(null=True, blank=True)  # of the event, or without classes; other kinds have no days
    last_day = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)  # of an event only
    end_time = models.TimeField(null=True, blank=True)


class SchoolAnnouncementRead(models.Model):
    """That one person has read one announcement of their school."""

    announcement = models.ForeignKey(SchoolAnnouncement, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"], name="unique_read_of_school_announcement")]
