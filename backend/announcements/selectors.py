from django.db.models import Count, Exists, OuterRef
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts import roles
from accounts.models import User
from schools.models import School

from .models import Announcement, AnnouncementRead

STAFF_ROLES = [*roles.STAFF_ROLES, roles.ACCOUNTING_ADMIN, *roles.ACCOUNTING_STAFF]


def _staff():
    """Everyone an announcement is for: the staff who can log in, except those of demo schools."""
    return (User.objects.filter(groups__name__in=STAFF_ROLES, school__is_demo=False, school__deleted_at=None, school__status=School.Status.ACTIVE)
            .exclude(status=User.Status.SUSPENDED))


def showing():
    return Announcement.objects.filter(ended_at=None, show_until__gte=timezone.localdate())


def notices_for(user):
    """What this person's bell lists. A demo school has none."""
    if user.school.is_demo:
        return Announcement.objects.none()
    return showing().annotate(read=Exists(AnnouncementRead.objects.filter(announcement=OuterRef("pk"), user=user)))


def announcements_with_reads():
    """All of them for the super admin, with how many of today's staff have read each."""
    staff = _staff().distinct().count()
    reads = dict(AnnouncementRead.objects.filter(user__in=_staff()).values_list("announcement").annotate(n=Count("pk")))
    found = list(Announcement.objects.all())
    for a in found:
        a.read_count, a.staff_count = reads.get(a.pk, 0), staff
    return found


def announcement_or_404(pk):
    return get_object_or_404(Announcement, pk=pk)


def readers_by_school(announcement):
    """How many of each school's staff have read it, never who."""
    staff = _staff().values("school", "school__name", "school__product").annotate(n=Count("pk", distinct=True)).order_by("school__name", "school")
    reads = dict(announcement.reads.filter(user__in=_staff()).values_list("user__school").annotate(n=Count("pk")))
    return [{"id": s["school"], "name": s["school__name"], "product": s["school__product"], "read": reads.get(s["school"], 0), "staff": s["n"]} for s in staff]
