from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from accounts.models import ChosenLogin
from schools.models import School


def money_field(**kwargs):
    return models.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class Method(models.TextChoices):
    CASH = "Cash"
    GCASH = "GCash"
    MAYA = "Maya"
    BANK = "Bank"
    CHECK = "Check"


class Contact(models.Model):
    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")
    tin = models.CharField(max_length=20, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["name", "id"]


class NameParts(models.Model):
    """`name` is built from these and is what every list and payslip shows. Empty on a record saved before the parts were asked for."""

    first_name = models.CharField(max_length=70, blank=True, default="")
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70, blank=True, default="")

    class Meta:
        abstract = True


class Customer(Contact, NameParts):
    class Kind(models.TextChoices):
        CUSTOMER = "Customer"
        STUDENT = "Student"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CUSTOMER)
    code = models.CharField(max_length=20, blank=True)  # a student's LRN, or the ID number of anyone without one; services never leave it blank
    # Only for a student. phone is then the guardian's.
    grade = models.CharField(max_length=20, blank=True, default="")  # one of cashier.models.GRADE_LEVELS
    section = models.CharField(max_length=50, blank=True, default="")
    guardian_name = models.CharField(max_length=150, blank=True, default="")
    # Who agreed to the privacy notice on the online form, and when. Empty for someone the school typed in or uploaded.
    consent_name = models.CharField(max_length=150, blank=True, default="", editable=False)
    consent_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Their log in, once the office gives them one. It opens only their own bills and payments.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL, related_name="payer")
    # Set when the office removed someone who has bills or payments: off every list, but the records keep their name.
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(Contact.Meta):
        constraints = [models.UniqueConstraint("school", Lower("code"), name="unique_customer_code_per_school")]


class Registration(NameParts, ChosenLogin):
    """What a student sent from the school's online form. Not on file until the office approves it; it is then deleted."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=6, editable=False)  # six random digits the student tells the office
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=12, blank=True, default="")  # the LRN
    grade = models.CharField(max_length=20)
    section = models.CharField(max_length=50, blank=True, default="")
    guardian_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30)
    email = models.EmailField(max_length=254, blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")
    consent_name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)  # also when they agreed to the privacy notice

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="unique_registration_number_per_school")]


class Supplier(Contact):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")


class Supply(models.Model):
    """Something the school sells at the counter, such as an ID holder, and how many are left."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=100)
    price = money_field()
    quantity = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [Lower("name"), "id"]
        constraints = [models.UniqueConstraint("school", Lower("name"), name="unique_supply_name_per_school")]


class Invoice(models.Model):
    """A bill sent to a customer. Never edited or deleted: a mistake is voided."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="invoices")
    issue_date = models.DateField()
    due_date = models.DateField()
    notes = models.CharField(max_length=300, blank=True, default="")
    total = money_field()
    voided = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="unique_invoice_number_per_school")]


class InvoiceLine(models.Model):
    """Belongs to a client through its invoice."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = money_field()
    amount = money_field()

    class Meta:
        ordering = ["id"]


class Receipt(models.Model):
    """Money received: against an invoice, or a direct sale. Never deleted: a mistake is voided."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.PROTECT, related_name="receipts")
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # none for a walk-in
    payer = models.CharField(max_length=150)  # as written on the receipt
    description = models.CharField(max_length=200)
    amount = money_field()
    method = models.CharField(max_length=10, choices=Method.choices)
    reference = models.CharField(max_length=60, blank=True, default="")  # who handed over the cash, or the reference number of any other payment
    voided = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=200, blank=True, default="")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["school", "number"], name="unique_accounting_receipt_per_school"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="accounting_receipt_positive"),
        ]
        indexes = [models.Index(fields=["school", "created_at"])]


class ReceiptLine(models.Model):
    """One item of a direct sale. A payment on an invoice has none: the invoice lists the items."""

    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=200)
    amount = money_field()
    # Set when it was taken from stock, so voiding the receipt can put it back.
    supply = models.ForeignKey(Supply, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    quantity = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["id"]


class Expense(models.Model):
    """A bill or a cash expense. Never deleted: a mistake is voided."""

    class Category(models.TextChoices):
        STOCK = "Stock for resale"
        SALARIES = "Salaries"
        SUPPLIES = "Supplies"
        RENT = "Rent"
        UTILITIES = "Utilities"
        TRANSPORT = "Transport"
        REPAIRS = "Repairs"
        TAXES = "Taxes and fees"
        OTHER = "Other"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT, related_name="expenses")
    category = models.CharField(max_length=20, choices=Category.choices)
    description = models.CharField(max_length=200)
    reference = models.CharField(max_length=60, blank=True, default="")  # the supplier's receipt or invoice number
    bill_date = models.DateField()
    due_date = models.DateField()
    amount = money_field()
    voided = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["school", "number"], name="unique_expense_number_per_school"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="expense_amount_positive"),
        ]


class ExpensePayment(models.Model):
    """Money paid out against an expense."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, related_name="payments")
    amount = money_field()
    method = models.CharField(max_length=10, choices=Method.choices)
    reference = models.CharField(max_length=60, blank=True, default="")
    voided = models.BooleanField(default=False)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="expense_payment_positive")]
        indexes = [models.Index(fields=["school", "created_at"])]
