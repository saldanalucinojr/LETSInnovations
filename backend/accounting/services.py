from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from accounts.services import record_event
from schools.models import School

from .models import Customer, Expense, ExpensePayment, Invoice, InvoiceLine, Receipt, Supplier

LIMIT = Decimal("9999999999.99")


class RuleBroken(Exception):
    """A business rule refused the change; the message is shown to the user."""


def create_customer(school, **data):
    return Customer.objects.create(school=school, **data)


def create_supplier(school, **data):
    return Supplier.objects.create(school=school, **data)


def update_contact(contact, **data):
    for field, value in data.items():
        setattr(contact, field, value)
    contact.save()
    return contact


def _next_number(model, school_id):
    """Numbers run without gaps per client. Rows are never deleted, so the highest one is the last one used."""
    School.objects.select_for_update().get(pk=school_id)  # two people cannot take the same number
    return (model.objects.filter(school_id=school_id).aggregate(n=Max("number"))["n"] or 0) + 1


def _paid(rows):
    return rows.filter(voided=False).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")


@transaction.atomic
def create_invoice(user, *, customer, issue_date, due_date, lines, notes=""):
    """customer must already be known to belong to the user's client."""
    rows = [InvoiceLine(**line, amount=(line["quantity"] * line["unit_price"]).quantize(Decimal("0.01"), ROUND_HALF_UP)) for line in lines]
    total = sum(r.amount for r in rows)
    if not 0 < total <= LIMIT:
        raise RuleBroken("The invoice total must be above zero and below 10 billion.")
    invoice = Invoice.objects.create(school_id=user.school_id, number=_next_number(Invoice, user.school_id), customer=customer,
                                     issue_date=issue_date, due_date=due_date, notes=notes, total=total, created_by=user)
    for row in rows:
        row.invoice = invoice
    InvoiceLine.objects.bulk_create(rows)
    return invoice


@transaction.atomic
def void_invoice(user, invoice):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.voided:
        raise RuleBroken("This invoice is already void.")
    if _paid(invoice.receipts):
        raise RuleBroken("This invoice has payments. Void them first.")
    invoice.voided = True
    invoice.save(update_fields=["voided"])
    record_event(user, f"Invoice INV-{invoice.number:06d} was voided by {user.name}", user.school)


@transaction.atomic
def record_receipt(user, *, amount, method, invoice=None, payer="", description="", reference=""):
    """invoice must already be known to belong to the user's client."""
    if invoice:
        # Locked, so two people cannot both take the balance.
        invoice = Invoice.objects.select_for_update(of=("self",)).select_related("customer").get(pk=invoice.pk)
        if invoice.voided:
            raise RuleBroken("This invoice is void.")
        balance = invoice.total - _paid(invoice.receipts)
        if amount > balance:
            raise RuleBroken(f"Only {balance:,.2f} is still owed on this invoice." if balance else "This invoice is already paid.")
        payer = payer or invoice.customer.name
        description = description or f"Invoice INV-{invoice.number:06d}"
    elif not payer or not description:
        raise RuleBroken("Enter who paid and what it was for.")
    return Receipt.objects.create(school_id=user.school_id, number=_next_number(Receipt, user.school_id), invoice=invoice, payer=payer,
                                  description=description, amount=amount, method=method, reference=reference, received_by=user)


@transaction.atomic
def void_receipt(user, receipt, reason):
    receipt = Receipt.objects.select_for_update().get(pk=receipt.pk)
    if receipt.voided:
        raise RuleBroken("This receipt is already void.")
    receipt.voided, receipt.void_reason = True, f"{reason} ({timezone.localdate():%Y-%m-%d})"[:200]
    receipt.save(update_fields=["voided", "void_reason"])
    record_event(user, f"Receipt R-{receipt.number:06d} was voided by {user.name}: {reason}", user.school)


@transaction.atomic
def create_expense(user, *, paid_with="", **data):
    """data["supplier"] must already belong to the user's client. paid_with is set when it was paid on the spot."""
    expense = Expense.objects.create(school_id=user.school_id, number=_next_number(Expense, user.school_id), created_by=user, **data)
    if paid_with:
        ExpensePayment.objects.create(school_id=user.school_id, expense=expense, amount=expense.amount, method=paid_with, paid_by=user)
    return expense


@transaction.atomic
def pay_expense(user, expense, *, amount, method, reference=""):
    """expense must already belong to the user's client."""
    expense = Expense.objects.select_for_update().get(pk=expense.pk)  # two people cannot both pay the balance
    if expense.voided:
        raise RuleBroken("This expense is void.")
    balance = expense.amount - _paid(expense.payments)
    if amount > balance:
        raise RuleBroken(f"Only {balance:,.2f} is still owed on this expense." if balance else "This expense is already paid.")
    return ExpensePayment.objects.create(school_id=user.school_id, expense=expense, amount=amount, method=method, reference=reference, paid_by=user)


@transaction.atomic
def void_expense(user, expense):
    expense = Expense.objects.select_for_update().get(pk=expense.pk)
    if expense.voided:
        raise RuleBroken("This expense is already void.")
    if _paid(expense.payments):
        raise RuleBroken("This expense has payments. Void them first.")
    expense.voided = True
    expense.save(update_fields=["voided"])
    record_event(user, f"Expense E-{expense.number:06d} was voided by {user.name}", user.school)


@transaction.atomic
def void_expense_payment(user, payment):
    if not ExpensePayment.objects.filter(pk=payment.pk, voided=False).update(voided=True):
        raise RuleBroken("This payment is already void.")
    record_event(user, f"A payment of {payment.amount:,.2f} on expense E-{payment.expense.number:06d} was voided by {user.name}", user.school)
