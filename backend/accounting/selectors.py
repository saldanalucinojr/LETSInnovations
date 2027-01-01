from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, Exists, F, Max, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, Lower, TruncMonth
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts import selectors as account_selectors
from accounts.roles import ACCOUNTING_STAFF
from schools.models import School

from .models import Customer, Expense, ExpensePayment, Invoice, Receipt, Registration, Supplier, Supply

ZERO = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))
REPORT_MAX_RECEIPTS = 5000  # the totals always count them all
MONTHS = 6  # how far back the overview looks, this month included


def customers_of(school_id):
    """The students and other payers on file, without those the office removed."""
    return Customer.objects.filter(school_id=school_id, removed_at=None)


def removed_customers_of(school_id):
    return Customer.objects.filter(school_id=school_id, removed_at__isnull=False)


def with_account(customers):
    """total_paid counts every receipt; owes is what is left on their invoices. Void ones count only for has_records."""
    def total(model, key, field):
        rows = model.objects.filter(voided=False, **{key: OuterRef("pk")}).order_by().values(key)
        return Coalesce(Subquery(rows.annotate(t=Sum(field)).values("t")), ZERO)

    return customers.annotate(total_paid=total(Receipt, "customer", "amount"),
                              owes=total(Invoice, "customer", "total") - total(Receipt, "invoice__customer", "amount"),
                              has_records=Exists(Invoice.objects.filter(customer=OuterRef("pk"))) | Exists(Receipt.objects.filter(customer=OuterRef("pk"))))


def account_of_payer_or_404(user):
    """Everything a student or other payer may see: their own record, bills and payments, and nobody else's."""
    customer = get_object_or_404(with_account(customers_of(user.school_id)), user=user)
    return {"school": user.school, "payer": customer, "invoices": invoices_of(user.school_id).filter(customer=customer),
            "receipts": receipts_of(user.school_id).filter(customer=customer)}


def school_of_link_or_404(slug):
    return get_object_or_404(School, slug=slug, product=School.Product.ACCOUNTING)


def find_registration(school_id, pk):
    return Registration.objects.filter(school_id=school_id, pk=pk).first()


def registrations_of(school_id):
    """The online registrations that wait to be checked. Each gets on_file: the student it may be about, found by LRN or else by name."""
    waiting = list(Registration.objects.filter(school_id=school_id))
    students = customers_of(school_id).filter(kind=Customer.Kind.STUDENT).annotate(lower=Lower("name")).filter(
        Q(code__in=[w.code for w in waiting if w.code]) | Q(lower__in=[w.name.lower() for w in waiting]))
    by_code, by_name = {s.code: s for s in students}, {s.lower: s for s in students}
    for w in waiting:
        w.on_file = by_code.get(w.code) or by_name.get(w.name.lower())
    return waiting


def suppliers_of(school_id):
    return Supplier.objects.filter(school_id=school_id)


def supplies_of(school_id):
    return Supply.objects.filter(school_id=school_id)


def with_paid(invoices):
    paid = Receipt.objects.filter(invoice=OuterRef("pk"), voided=False).values("invoice").annotate(t=Sum("amount")).values("t")
    return invoices.annotate(paid=Coalesce(Subquery(paid), ZERO))


def _receipts():
    return Receipt.objects.select_related("received_by", "customer").prefetch_related("lines")


def invoices_of(school_id):
    receipts = Prefetch("receipts", queryset=_receipts().order_by("number"))
    return with_paid(Invoice.objects.filter(school_id=school_id)).select_related("customer").prefetch_related("lines", receipts)


def owed(invoices):
    """Invoices that can still take a payment, the one due first on top."""
    return invoices.filter(voided=False, paid__lt=F("total")).order_by("due_date", "number")


def staff_of(school_id):
    """The staff the accounting admin manages. The admin is left out, so they cannot lock themselves out."""
    return account_selectors.users_of_school(school_id).filter(groups__name__in=ACCOUNTING_STAFF)


def _start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def receipts_of(school_id, start=None, end=None, received_by=None):
    """start and end are local dates, both included."""
    qs = _receipts().filter(school_id=school_id)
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


def _collected(receipts):
    """Totals of these receipts. Void ones are counted apart and never added."""
    live = Q(voided=False)
    t = receipts.aggregate(total=Coalesce(Sum("amount", filter=live), ZERO), count=Count("pk", filter=live), voided=Count("pk", filter=~live))
    methods = receipts.filter(live).order_by().values("method").annotate(amount=Sum("amount"), count=Count("pk")).order_by("-amount")
    return {**t, "methods": [{"label": m["method"], "amount": m["amount"], "count": m["count"]} for m in methods]}


def collector_or_404(school_id, user_id):
    """The id of someone who has collected or paid out for this school, so nobody else's staff can be asked about."""
    if not (Receipt.objects.filter(school_id=school_id, received_by=user_id).exists() or expense_payments_of(school_id).filter(paid_by=user_id).exists()):
        raise Http404
    return user_id


def _spent(school_id, start, end, paid_by=None, status=None):
    """The money paid out on expenses in the period, like _collected for receipts. Also who paid any of it."""
    everyone = expense_payments_of(school_id).filter(created_at__gte=_start_of(start), created_at__lt=_start_of(end + timedelta(days=1)))
    payments = everyone.filter(paid_by=paid_by) if paid_by else everyone
    if status:
        payments = payments.filter(voided=status == "Void")
    live = Q(voided=False)
    t = payments.aggregate(spent=Coalesce(Sum("amount", filter=live), ZERO), spent_count=Count("pk", filter=live), spent_voided=Count("pk", filter=~live))
    categories = payments.filter(live).order_by().values("expense__category").annotate(amount=Sum("amount"), count=Count("pk")).order_by("-amount")
    payers = everyone.filter(live).order_by().values_list("paid_by", "paid_by__name").distinct()
    return {**t, "categories": [{"label": c["expense__category"], "amount": c["amount"], "count": c["count"]} for c in categories],
            "expenses": payments.select_related("expense__supplier", "paid_by").order_by("created_at", "id")[:REPORT_MAX_RECEIPTS]}, payers


def report_of(school_id, start, end, received_by=None, status=None):
    """What was collected and what was paid out on expenses from start to end, both included, by everyone or by one person
    (their id). status keeps only the Posted or only the Void records. Void ones are never added to a total.
    people lists everyone who collected or paid out in the period, also when one person is chosen."""
    everyone = receipts_of(school_id, start, end)
    people = (everyone.filter(voided=False).order_by().values("received_by", "received_by__name")
              .annotate(amount=Sum("amount"), count=Count("pk")).order_by("received_by__name"))
    receipts = everyone.filter(received_by=received_by) if received_by else everyone
    if status:
        receipts = receipts.filter(voided=status == "Void")
    kinds = {name: _collected(receipts.filter(invoice__isnull=direct)) for name, direct in (("Invoice payments", False), ("Direct payments", True))}
    spent, payers = _spent(school_id, start, end, received_by, status)
    collected = _collected(receipts)
    people = list(people)
    known = {p["received_by"] for p in people}
    people += [{"received_by": pk, "received_by__name": name, "amount": Decimal("0"), "count": 0} for pk, name in payers if pk not in known]
    people.sort(key=lambda p: p["received_by__name"])
    return {**collected, **spent, "net": collected["total"] - spent["spent"], "start": start, "end": end,
            "kinds": [{"label": name, "amount": k["total"], "count": k["count"]} for name, k in kinds.items() if k["count"]],
            "people": [{"id": p["received_by"], "label": p["received_by__name"], "amount": p["amount"], "count": p["count"]} for p in people],
            "receipts": receipts.order_by("created_at", "number")[:REPORT_MAX_RECEIPTS]}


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
