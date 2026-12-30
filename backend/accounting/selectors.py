from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, F, Max, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts import selectors as account_selectors
from accounts.roles import ACCOUNTING_STAFF

from .models import Customer, Expense, ExpensePayment, Invoice, Receipt, Supplier

ZERO = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))
MONTHS = 6  # how far back the overview looks, this month included


def customers_of(school_id):
    return Customer.objects.filter(school_id=school_id)


def suppliers_of(school_id):
    return Supplier.objects.filter(school_id=school_id)


def with_paid(invoices):
    paid = Receipt.objects.filter(invoice=OuterRef("pk"), voided=False).values("invoice").annotate(t=Sum("amount")).values("t")
    return invoices.annotate(paid=Coalesce(Subquery(paid), ZERO))


def invoices_of(school_id):
    receipts = Prefetch("receipts", queryset=Receipt.objects.select_related("received_by").order_by("number"))
    return with_paid(Invoice.objects.filter(school_id=school_id)).select_related("customer").prefetch_related("lines", receipts)


def owed(invoices):
    """Invoices that can still take a payment, the one due first on top."""
    return invoices.filter(voided=False, paid__lt=F("total")).order_by("due_date", "number")


def staff_of(school_id):
    """The staff the business owner manages. The owner is left out, so they cannot lock themselves out."""
    return account_selectors.users_of_school(school_id).filter(groups__name__in=ACCOUNTING_STAFF)


def _start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def receipts_of(school_id, start=None, end=None, received_by=None):
    """start and end are local dates, both included."""
    qs = Receipt.objects.filter(school_id=school_id).select_related("received_by")
    if received_by:
        qs = qs.filter(received_by=received_by)
    if start:
        qs = qs.filter(created_at__gte=_start_of(start))
    if end:
        qs = qs.filter(created_at__lt=_start_of(end + timedelta(days=1)))
    return qs


def expenses_of(school_id):
    payments = Prefetch("payments", queryset=ExpensePayment.objects.select_related("paid_by"))
    return Expense.objects.filter(school_id=school_id).select_related("supplier").prefetch_related(payments)


def expense_payments_of(school_id):
    return ExpensePayment.objects.filter(school_id=school_id)


def get_or_404(queryset, pk):
    """queryset must already be one of the tenant-scoped ones above."""
    return get_object_or_404(queryset, pk=pk)


def _last_months(today):
    """The first day of each month shown, oldest first."""
    n = today.year * 12 + today.month - 1
    return [today.replace(year=m // 12, month=m % 12 + 1, day=1) for m in range(n - MONTHS + 1, n + 1)]


def summary(school_id):
    today = timezone.localdate()
    months = _last_months(today)
    since = _start_of(months[0])
    received = Receipt.objects.filter(school_id=school_id, voided=False)
    spent = ExpensePayment.objects.filter(school_id=school_id, voided=False)
    this_month = Q(created_at__gte=_start_of(months[-1]))

    by_month = lambda qs: {r["m"].date(): r["t"] for r in
                           qs.filter(created_at__gte=since).annotate(m=TruncMonth("created_at")).values("m").annotate(t=Sum("amount")).order_by()}
    total = lambda qs, field="amount": qs.aggregate(t=Coalesce(Sum(field), ZERO))["t"]
    split = lambda qs, field: [{"label": r[field], "amount": r["t"]} for r in
                               qs.filter(this_month).values(field).annotate(t=Sum("amount")).order_by("-t")]

    live = with_paid(Invoice.objects.filter(school_id=school_id, voided=False))
    unpaid = owed(live)
    overdue = unpaid.filter(due_date__lt=today)
    late = overdue.aggregate(amount=Coalesce(Sum(F("total") - F("paid")), ZERO), invoices=Count("pk"), customers=Count("customer", distinct=True))

    # Days from the invoice date to the receipt that settled it, by the month it was settled.
    days = {m: [] for m in months}
    settled = live.filter(paid=F("total")).annotate(at=Max("receipts__created_at", filter=Q(receipts__voided=False))).filter(at__gte=since)
    for issued, at in settled.values_list("issue_date", "at"):
        paid_on = timezone.localtime(at).date()
        days[paid_on.replace(day=1)].append(max(0, (paid_on - issued).days))

    money_in, money_out = by_month(received), by_month(spent)
    return {
        "months": [{"month": m, "received": money_in.get(m, 0), "spent": money_out.get(m, 0),
                    "days_to_pay": round(sum(days[m]) / len(days[m]), 1) if days[m] else None} for m in months],
        "today": total(received.filter(created_at__gte=_start_of(today))),
        "receivable": total(unpaid, F("total") - F("paid")),
        "overdue": late,
        # A voided expense never has live payments, so the difference is exactly what is still owed.
        "payable": total(Expense.objects.filter(school_id=school_id, voided=False)) - total(spent),
        "methods": split(received, "method"),
        "categories": split(spent, "expense__category"),
    }
