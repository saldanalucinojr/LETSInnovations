from django.contrib.auth.models import Group
from django.shortcuts import get_object_or_404

from .models import AuditEvent, User


def school_users():
    """Users that belong to a school. Super admins are deliberately never returned by the dashboard API."""
    return User.objects.filter(is_superuser=False).select_related("school").prefetch_related("groups").order_by("name", "id")


def list_school_users(school_id=None):
    qs = school_users()
    return qs.filter(school_id=school_id) if school_id else qs


def get_school_user_or_404(user_id):
    return get_object_or_404(school_users(), pk=user_id)


def email_taken(email, exclude_id=None):
    return User.objects.filter(email__iexact=email.strip()).exclude(pk=exclude_id).exists()


def role_names():
    return list(Group.objects.order_by("id").values_list("name", flat=True))


def recent_events(limit=20):
    return AuditEvent.objects.all()[:limit]


# ---------- tenant-scoped reads for a school admin: every query filters by the caller's school ----------
def users_of_school(school_id):
    return school_users().filter(school_id=school_id)


def get_user_of_school_or_404(school_id, user_id):
    """A user from another school is a 404, the same as a user that does not exist."""
    return get_object_or_404(users_of_school(school_id), pk=user_id)


def recent_events_of_school(school_id, limit=20):
    return AuditEvent.objects.filter(school_id=school_id)[:limit]
