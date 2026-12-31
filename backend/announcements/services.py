from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.services import record_event

from .models import Announcement, SchoolAnnouncement


@transaction.atomic
def post(*, actor, **fields):
    announcement = Announcement.objects.create(**fields)
    record_event(actor, f"Announcement posted to all schools: {announcement.title}")
    return announcement


@transaction.atomic
def post_to_school(*, actor, **fields):
    announcement = SchoolAnnouncement.objects.create(school=actor.school, **fields)
    record_event(actor, f"Announcement posted: {announcement.title}", school=actor.school)
    return announcement


# ---------- both kinds of announcement ----------
def _school(announcement):
    return getattr(announcement, "school", None)  # whose activity log a change goes into; one of the platform has none


def _locked(announcement):
    # An announcement that has ended is history: changing it would reach nobody.
    fresh = type(announcement).objects.select_for_update().filter(pk=announcement.pk).first()
    if fresh is None or not fresh.showing:
        raise ValidationError({"detail": "This announcement has already ended. Post a new one."})
    return fresh


@transaction.atomic
def edit(announcement, *, actor, notify_again=False, **fields):
    announcement = _locked(announcement)
    for name, value in fields.items():
        setattr(announcement, name, value)
    if notify_again:
        announcement.posted_at = timezone.now()
        announcement.reads.all().delete()
    announcement.save()
    record_event(actor, f"Announcement edited{' and sent again' if notify_again else ''}: {announcement.title}", school=_school(announcement))
    return announcement


@transaction.atomic
def end(announcement, *, actor):
    announcement = _locked(announcement)
    announcement.ended_at = timezone.now()
    announcement.save(update_fields=["ended_at"])
    record_event(actor, f"Announcement ended: {announcement.title}", school=_school(announcement))
    return announcement


@transaction.atomic
def delete(announcement, *, actor):
    record_event(actor, f"Announcement deleted: {announcement.title}", school=_school(announcement))
    announcement.delete()


def mark_read(announcement, user):
    Read = announcement.reads.model
    Read.objects.bulk_create([Read(announcement=announcement, user=user)], ignore_conflicts=True)
