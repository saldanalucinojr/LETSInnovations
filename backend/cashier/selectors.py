import re
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone

from academics.models import SchoolYear
from schools.models import School

from .models import Payment, PaymentLine, Student

# Every function takes the school id first and filters by it. Nothing here can return another school's rows,
# except what is about an LRN, at the end.


def students_of(school_id, q=""):
    closed = SchoolYear.objects.filter(school_id=OuterRef("school_id"), closed_at__isnull=False).order_by("-closed_at")
    qs = Student.objects.filter(school_id=school_id).select_related("user", "section", "details").annotate(
        closed_year=Subquery(closed.values("name")[:1]),
        closed_at=Subquery(closed.values("closed_at")[:1]),
        current_year=Subquery(SchoolYear.objects.filter(school_id=OuterRef("school_id"), is_current=True).values("name")[:1]),
        total_paid=Coalesce(
            Sum("payments__amount", filter=Q(payments__status=Payment.Status.POSTED)),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
    )
    q = q.strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(student_no__icontains=q) | Q(guardian_name__icontains=q))
    return qs.order_by("name", "id")  # the sum above makes Django drop the model's own ordering


def student_type(student):
    """New student or Transferee until a school year is closed on them, Old student from then on. Whoever is approved after
    the close, or for a later year, keeps their type until the next one. "" when the school never recorded it.
    student must come from students_of."""
    details = getattr(student, "details", None)
    kind, year = (details.kind, details.enrolled_year) if details else ("", "")
    if student.closed_at:
        if (details and details.enrolled_at or student.created_at) >= student.closed_at:
            return kind
        if not year or year <= student.closed_year:
            return "Old student"
    if year and student.current_year and year < student.current_year:  # years added before closing existed
        return "Old student"
    return kind


def transferred_from(student):
    """The school a transferee came from, "" for everyone else. It stays after they become an old student."""
    details = getattr(student, "details", None)
    if details is None:
        return ""
    if details.kind == "Transferee":
        return details.previous_school or "another school"
    return details.transferred_from


def student_of_user(school_id, user_id):
    return students_of(school_id).filter(user_id=user_id).first()


def children_of(school_id, parent_id):
    return students_of(school_id).filter(parent_id=parent_id)


def get_student_or_404(school_id, pk):
    return get_object_or_404(students_of(school_id), pk=pk)


def find_active_student(school_id, pk):
    return Student.objects.filter(school_id=school_id, pk=pk, status=Student.Status.ACTIVE).first()


def student_no_taken(school_id, student_no, exclude_id=None):
    return Student.objects.filter(school_id=school_id, student_no__iexact=student_no.strip()).exclude(pk=exclude_id).exists()


def payments_of(school_id, student_id=None, category=None, status=None, limit=200):
    qs = Payment.objects.filter(school_id=school_id).select_related("student", "received_by").prefetch_related("lines")
    if student_id:
        qs = qs.filter(student_id=student_id)
    if category:
        qs = qs.filter(id__in=PaymentLine.objects.filter(payment__school_id=school_id, category=category).values("payment_id"))
    if status:
        qs = qs.filter(status=status)
    return qs[:limit]


def get_payment_or_404(school_id, pk):
    return get_object_or_404(Payment.objects.filter(school_id=school_id).select_related("student", "received_by").prefetch_related("lines"), pk=pk)


def receipt_header(school):
    """What the top of every receipt says about the school."""
    return {"school": school.name, "address": ", ".join(filter(None, (school.address, school.barangay, school.city, school.province))), "tin": school.tin}


def today_summary(school_id):
    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    posted = Payment.objects.filter(school_id=school_id, status=Payment.Status.POSTED, created_at__gte=start)
    lines = PaymentLine.objects.filter(payment__in=posted)
    by_category = {row["category"]: row for row in lines.values("category").annotate(total=Sum("amount"), count=Count("id"))}
    money = lambda d: f"{d:.2f}"  # money travels as strings so no float rounding ever touches it
    total = posted.aggregate(t=Coalesce(Sum("amount"), Value(Decimal("0.00"))))["t"]
    return {
        "total": money(total),
        "count": posted.count(),
        "by_category": [
            {"category": c, "total": money(by_category[c]["total"]) if c in by_category else "0.00", "count": by_category[c]["count"] if c in by_category else 0}
            for c in Payment.Category.values
        ],
    }


def month_summary(school_id):
    """This month against last month, a 12-month series for the year, and this month by category. Money as strings."""
    today = timezone.localdate()
    aware = lambda d: timezone.make_aware(datetime.combine(d, time.min))
    first = today.replace(day=1)
    prev_first = (first - timedelta(days=1)).replace(day=1)
    year_start = today.replace(month=1, day=1)
    money = lambda d: f"{(d or Decimal('0')):.2f}"
    posted = Payment.objects.filter(school_id=school_id, status=Payment.Status.POSTED)
    this_month = posted.filter(created_at__gte=aware(first))
    totals = {r["m"].date().replace(day=1): r["t"] for r in posted.filter(created_at__gte=aware(year_start)).annotate(m=TruncMonth("created_at")).values("m").annotate(t=Sum("amount"))}
    cats = {r["category"]: r["t"] for r in PaymentLine.objects.filter(payment__in=this_month).values("category").annotate(t=Sum("amount"))}
    return {
        "total": money(this_month.aggregate(t=Sum("amount"))["t"]),
        "count": this_month.count(),
        "last_total": money(posted.filter(created_at__gte=aware(prev_first), created_at__lt=aware(first)).aggregate(t=Sum("amount"))["t"]),
        "voided": Payment.objects.filter(school_id=school_id, status=Payment.Status.VOIDED, created_at__gte=aware(first)).count(),
        "by_category": [{"category": c, "total": money(cats.get(c))} for c in Payment.Category.values],
        "year": [money(totals.get(today.replace(month=m, day=1))) for m in range(1, 13)],
        "year_label": today.year,
        "active_students": Student.objects.filter(school_id=school_id, status=Student.Status.ACTIVE).count(),
    }


def report_of(school_id, start, end):
    """Everything collected from start to end (local dates, both included). Voided receipts are listed but never counted."""
    first = timezone.make_aware(datetime.combine(start, time.min))
    after = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    payments = Payment.objects.filter(school_id=school_id, created_at__gte=first, created_at__lt=after)
    posted = payments.filter(status=Payment.Status.POSTED)
    money = lambda d: f"{d:.2f}"
    methods = {r["method"]: r for r in posted.values("method").annotate(total=Sum("amount"), count=Count("id"))}
    cats = {r["category"]: r for r in PaymentLine.objects.filter(payment__in=posted).values("category").annotate(total=Sum("amount"), count=Count("id"))}
    total = posted.aggregate(t=Coalesce(Sum("amount"), Value(Decimal("0.00"))))["t"]
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "total": money(total), "count": posted.count(), "voided": payments.count() - posted.count(),
        "by_method": [{"method": m, "total": money(methods[m]["total"]), "count": methods[m]["count"]} for m in Payment.Method.values if m in methods],
        "by_category": [{"category": c, "total": money(cats[c]["total"]), "count": cats[c]["count"]} for c in Payment.Category.values if c in cats],
        "payments": payments.select_related("student", "received_by").prefetch_related("lines").order_by("created_at")[:REPORT_MAX_RECEIPTS],
    }


REPORT_MAX_RECEIPTS = 5000


def student_export(school_id, *, details):
    """Every student of the school as plain rows for a download. details adds what is personal: only when asked for."""
    students = Student.objects.filter(school_id=school_id).select_related("section", "details").order_by("name", "id")
    rows = []
    for s in students:
        row = {"student_no": s.student_no, "name": s.name, "grade": s.grade, "section": s.section.name if s.section else "",
               "status": s.status, "guardian_name": s.guardian_name, "guardian_phone": s.guardian_phone}
        if details:
            d = getattr(s, "details", None)
            row["contact_number"] = s.contact_number
            row.update({f: getattr(d, f, "") or "" for f in DETAIL_FIELDS})
            row["birth_date"] = d.birth_date.isoformat() if d and d.birth_date else ""
            row["documents"] = ", ".join(d.documents) if d else ""
        rows.append(row)
    return rows


DETAIL_FIELDS = ["kind", "name_extension", "birth_date", "sex", "birth_place", "mother_tongue", "strand", "previous_school", "address", "barangay", "city", "province", "email",
                 "father_name", "father_phone", "mother_name", "mother_phone", "guardian_relationship", "documents"]


def lrns_of(student):
    """The student number is the LRN, unless the school gave a number of its own. The LRN is then in the details."""
    details = getattr(student, "details", None)
    return {n for n in (student.student_no, details.lrn if details else "") if re.fullmatch(r"[0-9]{12}", n)}


def lrns_active_elsewhere(school, lrns):
    """Which of these LRNs belong to an Active student of another school. It never says which school.
    Suspended, trashed and demo schools hold nobody back, and a demo school is not held back itself."""
    if school.is_demo or not lrns:
        return set()
    rows = Student.objects.filter(Q(student_no__in=lrns) | Q(details__lrn__in=lrns), status=Student.Status.ACTIVE, school__status=School.Status.ACTIVE,
                                  school__deleted_at=None, school__is_demo=False).exclude(school=school)
    return {n for row in rows.values_list("student_no", "details__lrn") for n in row if n in lrns}


def students_with_lrn(lrn):
    """For the super admin only: every school's student with this LRN."""
    return Student.objects.filter(Q(student_no=lrn) | Q(details__lrn=lrn), school__deleted_at=None, school__is_demo=False).select_related("school", "user").order_by("status", "id")


def real_student_or_404(pk):
    """For the super admin only: a student of any school that is not a demo or in the Trash."""
    return get_object_or_404(Student.objects.select_related("school").filter(school__deleted_at=None, school__is_demo=False), pk=pk)
