from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from accounting.models import Contact, Expense, NameParts, money_field
from schools.models import School


class GovernmentNumbers(models.Model):
    sss_no = models.CharField(max_length=20, blank=True, default="")
    philhealth_no = models.CharField(max_length=20, blank=True, default="")
    pagibig_no = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        abstract = True


class Employee(Contact, NameParts, GovernmentNumbers):
    """Someone the school pays a salary. Not the same as a log in: the office gives one only when it is wanted."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20, editable=False)  # EMP-0001, given by the system
    position = models.CharField(max_length=80)
    monthly_salary = money_field()
    minimum_wage = models.BooleanField(default=False)  # no withholding tax is taken from a minimum wage earner
    # Who agreed to the privacy notice on the online form, and when. Empty for someone the school typed in.
    consent_name = models.CharField(max_length=150, blank=True, default="", editable=False)
    consent_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Their log in, once the office gives them one. It opens only their own payslips. "employee" is taken by the SIS.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL, related_name="payroll_employee")
    # Set when the office removed someone who has payslips: off every list, but the payslips keep their name.
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(Contact.Meta):
        constraints = [
            models.UniqueConstraint("school", Lower("code"), name="unique_employee_code_per_school"),
            models.CheckConstraint(condition=Q(monthly_salary__gt=0), name="employee_salary_positive"),
        ]


class EmployeeRegistration(Contact, NameParts, GovernmentNumbers):
    """What an employee sent from the school's online form. Not on file until the office approves it; it is then deleted."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=6, editable=False)  # six random digits the employee tells the office
    position = models.CharField(max_length=80)
    consent_name = models.CharField(max_length=150)
    # The log in they chose. Only the hash of the password is stored. Both are empty on a registration sent before the form asked for them.
    username = models.CharField(max_length=254, blank=True, default="")
    password = models.CharField(max_length=128, blank=True, default="", editable=False)

    @property
    def has_password(self):
        return bool(self.password)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="unique_employee_registration_number")]


class Payroll(models.Model):
    """The salaries of one period. The office may change a draft. Once final it is never edited or deleted: a mistake is voided."""

    class Part(models.TextChoices):
        FIRST = "First half"  # the 1st to the 15th
        SECOND = "Second half"  # the 16th to the end of the month
        WHOLE = "Whole month"

    class Status(models.TextChoices):
        DRAFT = "Draft"
        FINAL = "Final"
        VOID = "Void"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    part = models.CharField(max_length=20, choices=Part.choices)
    start = models.DateField()
    end = models.DateField()
    pay_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    # What a final payroll cost the school, on the Expenses page: the take-home pay, and what goes to the government.
    salaries = models.OneToOneField(Expense, null=True, blank=True, on_delete=models.PROTECT, related_name="payroll_salaries")
    government = models.OneToOneField(Expense, null=True, blank=True, on_delete=models.PROTECT, related_name="payroll_government")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    finalized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    finalized_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # also moves when a payslip changes, so the admin finalizes what they saw

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="unique_payroll_number_per_school")]


class Payslip(models.Model):
    """One employee in one payroll. Every amount is stored, so new rates or a new salary never change an old payslip.
    It belongs to a school through its payroll."""

    payroll = models.ForeignKey(Payroll, on_delete=models.CASCADE, related_name="payslips")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    monthly_salary = money_field()
    minimum_wage = models.BooleanField()
    basic = money_field()  # the part of the salary for this period
    # typed by the office
    absences = money_field(default=0)
    overtime = money_field(default=0)  # and other extra pay, taxed
    allowance = money_field(default=0)  # not taxed
    loans = money_field(default=0)  # a one-time amount; repeating ones are Deduction
    other_deductions = money_field(default=0)
    note = models.CharField(max_length=200, blank=True, default="")
    # typed over what would be worked out, on this payslip only. Empty means work it out
    sss_override = money_field(null=True, blank=True)
    philhealth_override = money_field(null=True, blank=True)
    pagibig_override = money_field(null=True, blank=True)
    tax_override = money_field(null=True, blank=True)
    # computed
    gross = money_field()
    sss = money_field()
    philhealth = money_field()
    pagibig = money_field()
    tax = money_field()
    net = money_field()
    # what the school adds on top
    sss_employer = money_field()
    philhealth_employer = money_field()
    pagibig_employer = money_field()

    class Meta:
        ordering = ["employee__name", "id"]
        constraints = [models.UniqueConstraint(fields=["payroll", "employee"], name="one_payslip_per_employee")]


class Deduction(models.Model):
    """Something taken from an employee's pay every payroll until it is deleted, or until its total is paid: insurance, a loan."""

    class Schedule(models.TextChoices):
        SPLIT = "Split"  # half on each half of the month
        FIRST = "First half"
        SECOND = "Second half"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="deductions")
    name = models.CharField(max_length=60)
    amount = money_field()  # for one month
    schedule = models.CharField(max_length=12, choices=Schedule.choices, default=Schedule.SPLIT)
    total = money_field(null=True, blank=True)  # of a loan. Empty for one that never finishes
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="deduction_amount_positive")]


class PayslipDeduction(models.Model):
    """A Deduction as it was taken on one payslip. What is still owed is worked out from these, so voiding a payroll gives it back."""

    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name="lines")
    deduction = models.ForeignKey(Deduction, null=True, blank=True, on_delete=models.SET_NULL, related_name="lines")
    name = models.CharField(max_length=60)
    scheduled = money_field()  # what this payroll's share was
    amount = money_field()  # what was taken: less when the pay was short, more when catching up
    balance = money_field(null=True, blank=True)  # of a loan, after this payslip

    class Meta:
        ordering = ["id"]


class PayrollRates(models.Model):
    """The government rates a school changed. A school without a row uses the official ones in rates.py."""

    school = models.OneToOneField(School, on_delete=models.PROTECT, related_name="+")
    data = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)
