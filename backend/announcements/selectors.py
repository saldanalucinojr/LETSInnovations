from django.db.models import Count, Exists, Max, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from academics.models import SchoolYear
from accounts import roles
from accounts.models import User
from schools.models import School

from .models import Announcement, AnnouncementRead, SchoolAnnouncement, SchoolAnnouncementRead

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


# ---------- a school's own announcements ----------
# The groups a school admin chooses from: the field, what people call it, and the roles in it.
GROUPS = [
    ("for_teachers", "Teachers", [roles.TEACHER]),
    ("for_office", "Registrar and Cashier", [roles.REGISTRAR, roles.CASHIER]),
    ("for_students", "Students", [roles.STUDENT]),
    ("for_parents", "Parents", [roles.PARENT]),
]
READER_ROLES = [role for _, _, names in GROUPS for role in names]


def school_announcements_for(user, *, past=False):
    """What this person's school announced to their group: what shows now, and with `past` the rest of this school year."""
    role = user.role
    group = next(field for field, _, names in GROUPS if role in names)
    wanted = Q(ended_at=None, show_until__gte=timezone.localdate())
    if past:
        # A school year starts when the one before it closed. The current year may be closed too, until the next is added.
        since = SchoolYear.objects.filter(school=user.school_id, is_current=False).aggregate(at=Max("closed_at"))["at"]
        wanted |= Q(posted_at__gt=since) if since else Q(pk__isnull=False)
    return (SchoolAnnouncement.objects.filter(wanted, school=user.school_id, **{group: True})
            .annotate(read=Exists(SchoolAnnouncementRead.objects.filter(announcement=OuterRef("pk"), user=user))))


def announcements_of(school):
    """All of them for the school admin, with how many people of each chosen group have read each. Only people who can log in count."""
    people = User.objects.filter(school=school, groups__name__in=READER_ROLES).exclude(status=User.Status.SUSPENDED)
    total = dict(people.values_list("groups__name").annotate(n=Count("pk")))
    read = {(a, role): n for a, role, n in SchoolAnnouncementRead.objects.filter(announcement__school=school, user__in=people)
            .values_list("announcement", "user__groups__name").annotate(n=Count("pk"))}
    found = list(SchoolAnnouncement.objects.filter(school=school))
    for a in found:
        a.readers = [{"name": name, "read": sum(read.get((a.pk, r), 0) for r in names), "people": sum(total.get(r, 0) for r in names)}
                     for field, name, names in GROUPS if getattr(a, field)]
    return found


def school_announcement_or_404(school, pk):
    return get_object_or_404(SchoolAnnouncement, pk=pk, school=school)
