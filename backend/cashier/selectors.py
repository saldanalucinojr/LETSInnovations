from datetime import datetime, time
from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Payment, PaymentLine, Student

# Every function takes the school id first and filters by it. Nothing here can return another school's rows.


def students_of(school_id, q=""):
    qs = Student.objects.filter(school_id=school_id).annotate(
        total_paid=Coalesce(
            Sum("payments__amount", filter=Q(payments__status=Payment.Status.POSTED)),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
    )
    q = q.strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(student_no__icontains=q) | Q(guardian_name__icontains=q))
    return qs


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
