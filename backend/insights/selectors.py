"""The super admin's Platform Reports. Counts only: no amounts of money, and no names of students, parents, payers or employees."""

from datetime import timedelta

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import Count, DateField, Max, Q, Sum
from django.db.models.functions import Greatest, Length, TruncDay, TruncMonth
from django.utils import timezone

from accounting.models import Customer, Receipt
from accounts import roles
from accounts.models import User
from cashier.models import Payment, Student
from chat.models import Message
from enrollment.models import StudentDetails
from files.models import SchoolFile
from schools.backup import FILE_TABLES, TABLES
from schools.models import School

from .models import DailyCount, SiteVisit

DAILY_UP_TO = 62  # days; a longer period is drawn by month
QUIET_DAYS = 30
STAFF = [*roles.STAFF_ROLES, roles.ACCOUNTING_ADMIN, *roles.ACCOUNTING_STAFF]
FULL_PERCENT = 80
EXPIRY_DAYS = 30


# ---------- shared ----------
def _schools(product):
    """Real clients: no demos, and nothing in the Trash."""
    found = School.objects.filter(is_demo=False, deleted_at=None)
    return found.filter(product=product) if product else found


def _per_school(rows, path="school"):
    return dict(rows.values_list(path).annotate(n=Count("pk")).order_by())


def _in(period, field="created_at"):
    return {f"{field}__date__range": period}


def _starts(period):
    """The first day of every bar of a chart."""
    first, last = period
    if (last - first).days <= DAILY_UP_TO:
        return "day", [first + timedelta(days=n) for n in range((last - first).days + 1)]
    months, day = [], first.replace(day=1)
    while day <= last:
        months.append(day)
        day = (day + timedelta(days=32)).replace(day=1)
    return "month", months


def _trends(period, **series):
    """series: name=(rows, date field, what to add up)."""
    unit, starts = _starts(period)
    trunc = TruncDay if unit == "day" else TruncMonth
    found = {
        name: dict(rows.annotate(start=trunc(field, output_field=DateField())).values_list("start").annotate(n=add).order_by())
        for name, (rows, field, add) in series.items()
    }
    return {"unit": unit, "series": [{"name": name, "points": [{"start": s, "count": values.get(s, 0)} for s in starts]} for name, values in found.items()]}


def _counted(kind, period):
    return DailyCount.objects.filter(kind=kind, date__range=period)


EACH = Count("pk")
ADDED = Sum("count")


# ---------- schools ----------
def schools_report(period, product=""):
    schools = _schools(product)
    pupils = Student.objects.filter(school__in=schools)
    payers = Customer.objects.filter(school__in=schools, kind=Customer.Kind.STUDENT, removed_at=None)
    receipts = [m.objects.filter(school__in=schools, **_in(period)) for m in (Payment, Receipt)]
    # A school has one product only, so its numbers come from one of the two tables.
    students = _per_school(pupils) | _per_school(payers)
    issued = _per_school(receipts[0]) | _per_school(receipts[1])
    users = _per_school(User.objects.filter(school__in=schools))
    seen = dict(User.objects.filter(school__in=schools).values_list("school").annotate(last=Max("last_seen")).order_by())
    trends = _trends(period, new_schools=(schools.filter(**_in(period)), "created_at", EACH), sis_students=(pupils.filter(**_in(period)), "created_at", EACH),
                     payers=(payers.filter(**_in(period)), "created_at", EACH), payments=(receipts[0], "created_at", EACH), receipts=(receipts[1], "created_at", EACH))
    return {
        "schools": [
            {"id": s.pk, "name": s.name, "product": s.product, "plan": s.plan, "status": s.status, "trial_days_left": s.trial_days_left,
             "users": users.get(s.pk, 0), "students": students.get(s.pk, 0), "receipts": issued.get(s.pk, 0),
             "last_active": seen.get(s.pk), "backed_up_at": s.backed_up_at, "created_at": s.created_at}
            for s in schools.order_by("name")
        ],
        "trends": _merge(trends, {"new_schools": ["new_schools"], "new_students": ["sis_students", "payers"], "receipts": ["payments", "receipts"]}),
    }


def _merge(trends, into):
    """Add series of the two products together."""
    points = {s["name"]: s["points"] for s in trends["series"]}
    return {"unit": trends["unit"], "series": [
        {"name": name, "points": [{"start": same[0]["start"], "count": sum(p["count"] for p in same)} for same in zip(*(points[p] for p in parts))]}
        for name, parts in into.items()
    ]}


# ---------- users ----------
def users_report(period, product=""):
    schools = _schools(product)
    users = User.objects.filter(school__in=schools)
    now = timezone.now()
    quiet_since = now - timedelta(days=QUIET_DAYS)
    never = Q(last_seen=None, last_login=None)
    recent = lambda days: Q(last_seen__gte=now - timedelta(days=days)) | Q(last_login__gte=now - timedelta(days=days))  # noqa: E731
    totals = users.aggregate(total=Count("pk"), active_7=Count("pk", filter=recent(7)), active_30=Count("pk", filter=recent(QUIET_DAYS)), never=Count("pk", filter=never))
    staff = (
        users.filter(groups__name__in=STAFF).exclude(status=User.Status.SUSPENDED).exclude(recent(QUIET_DAYS))
        .select_related("school").prefetch_related("groups").annotate(last=Greatest("last_seen", "last_login")).distinct().order_by("school__name", "name")
    )
    names = dict(schools.values_list("pk", "name"))
    return {
        **totals, "quiet": totals["total"] - totals["active_30"] - totals["never"],
        "roles": [{"name": name or "No role", "count": n} for name, n in users.values_list("groups__name").annotate(n=Count("pk", distinct=True)).order_by("-n")],
        "schools": [{"id": pk, "name": names[pk], "count": n} for pk, n in sorted(_per_school(users).items(), key=lambda i: -i[1])],
        "products": [{"name": p, "count": n} for p, n in users.values_list("school__product").annotate(n=Count("pk")).order_by("-n")],
        "inactive_staff": [{"id": u.pk, "name": u.name, "role": u.role, "school": u.school.name, "last_active": u.last} for u in staff],
        "trends": _trends(period, new_users=(users.filter(**_in(period)), "created_at", EACH),
                          logins=(_counted(DailyCount.Kind.LOGIN, period).filter(school__in=schools), "date", ADDED)),
    }


# ---------- system analytics ----------
def analytics_report(period, product=""):
    schools = _schools(product)
    mine = lambda model: model.objects.filter(school__in=schools, **_in(period))  # noqa: E731
    enrolled = StudentDetails.objects.filter(student__school__in=schools, **_in(period, "enrolled_at"))
    logins = _counted(DailyCount.Kind.LOGIN, period).filter(school__in=schools)
    demos = _counted(DailyCount.Kind.DEMO, period) if product != School.Product.SIS else DailyCount.objects.none()
    errors = _counted(DailyCount.Kind.ERROR, period)
    trends = _merge(
        _trends(period, payments=(mine(Payment), "created_at", EACH), receipts=(mine(Receipt), "created_at", EACH), enrollments=(enrolled, "enrolled_at", EACH),
                messages=(mine(Message), "created_at", EACH), files=(mine(SchoolFile), "created_at", EACH), logins=(logins, "date", ADDED),
                demos=(demos, "date", ADDED), errors=(errors, "date", ADDED)),
        {"receipts": ["payments", "receipts"], "enrollments": ["enrollments"], "messages": ["messages"], "files": ["files"], "logins": ["logins"], "demos": ["demos"], "errors": ["errors"]},
    )
    return {
        "totals": {s["name"]: sum(p["count"] for p in s["points"]) for s in trends["series"]},
        "logins": [{"id": pk, "name": name, "count": n} for pk, name, n in logins.values_list("school", "school__name").annotate(n=ADDED).order_by("-n")],
        "errors": [{"day": e.date, "address": e.address, "error": e.error, "count": e.count} for e in errors.order_by("-date", "-count")],
        "trends": trends,
    }


# ---------- database ----------
def database_health():
    # Raw SQL: the ORM has no function for the size of the database on disk.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_database_size(current_database())")
        size = cursor.fetchone()[0]
    limit = settings.DATABASE_LIMIT_MB * 1024 * 1024
    expires = settings.DATABASE_EXPIRES_ON
    days = (expires - timezone.localdate()).days if expires else None
    percent = round(size / limit * 100, 1)
    return {"size": size, "limit": limit, "percent": percent, "expires_on": expires, "days_left": days,
            "nearly_full": percent >= FULL_PERCENT, "expires_soon": days is not None and days <= EXPIRY_DAYS}


def _table_names():
    names = {m._meta.db_table: str(m._meta.verbose_name_plural).capitalize() for m in apps.get_models(include_auto_created=True)}
    names |= {apps.get_model(label)._meta.db_table: name for label, _, name in TABLES if name}
    return names | {"schools_schoollogo": "Logos", "token_blacklist_outstandingtoken": "Log in sessions", "token_blacklist_blacklistedtoken": "Ended sessions",
                    "django_cache": "Log in limits", "insights_dailycount": "Daily counts"}


def database_report(product=""):
    # Raw SQL again: sizes on disk come from PostgreSQL's own catalogue.
    with connection.cursor() as cursor:
        cursor.execute("SELECT relname, pg_total_relation_size(relid), n_live_tup FROM pg_stat_user_tables WHERE schemaname = current_schema() ORDER BY 2 DESC")
        tables = cursor.fetchall()
    names, sizes = _table_names(), {name: size for name, size, _ in tables}
    space = {}  # {school: [records, files]}
    for label, path, _ in TABLES:
        model, is_file = apps.get_model(label), label in FILE_TABLES
        # PostgreSQL only knows the size of a whole table, so each school gets its part by its bytes of files or its number of rows.
        parts = dict(model.objects.values_list(path).annotate(n=Sum(Length("data")) if is_file else Count("pk")).order_by())
        whole = sum(parts.values())
        for school, part in parts.items():
            if school and whole:
                space.setdefault(school, [0, 0])[is_file] += sizes.get(model._meta.db_table, 0) * part // whole
    health = database_health()
    rows, demo = [], 0
    for s in School.objects.all():
        records, files = space.get(s.pk, [0, 0])
        if s.is_demo:
            demo += records + files
        else:
            rows.append({"id": s.pk, "name": s.name, "product": s.product, "trashed": s.deleted_at is not None, "records": records, "files": files})
    records, files = (sum(r[k] for r in rows) for k in ("records", "files"))
    return {
        **health, "records": records, "files": files, "demo": demo, "system": max(health["size"] - records - files - demo, 0),
        "tables": [{"name": names.get(name, name), "size": size, "rows": max(n, 0)} for name, size, n in tables],
        "schools": sorted((r for r in rows if not product or r["product"] == product), key=lambda r: -(r["records"] + r["files"])),
    }


def visits(days=30):
    """Visitors and page views of the last days, day by day and page by page. Someone who comes on two days is two visitors."""
    today = timezone.localdate()
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    rows = SiteVisit.objects.filter(date__gte=dates[0])
    total = {"visitors": Count("visitor", distinct=True), "total": Sum("views")}
    found = {r["date"]: r for r in rows.values("date").annotate(**total)}
    names = dict(SiteVisit.Page.choices)
    return {
        "days": [{"date": d, "visitors": found[d]["visitors"] if d in found else 0, "views": found[d]["total"] if d in found else 0} for d in dates],
        "pages": [{"name": names.get(r["page"], r["page"]), "visitors": r["visitors"], "views": r["total"]}
                  for r in rows.values("page").annotate(**total).order_by("-visitors", "page")],
    }
