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
    """The salaries of one period. The finance officer fills in a draft and sends it. The accounting admin
    approves it or returns it. Once final it is never edited or deleted: a mistake is voided."""

    class Part(models.TextChoices):
        FIRST = "First half"  # the 1st to the 15th
        SECOND = "Second half"  # the 16th to the end of the month
        WHOLE = "Whole month"

    class Status(models.TextChoices):
        DRAFT = "Draft"
        WAITING = "Waiting"  # sent for approval: nobody changes the hours
        FINAL = "Final"
        VOID = "Void"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    part = models.CharField(max_length=20, choices=Part.choices)
    start = models.DateField()
    end = models.DateField()
    pay_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    work_days = models.PositiveSmallIntegerField(default=School.PayrollDays.FIVE)  # in a year, as the school had it set
    return_reason = models.CharField(max_length=200, blank=True, default="")  # why the admin sent it back, until it is sent again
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
    # typed by the finance officer
    overtime_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    absent_days = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    note = models.CharField(max_length=200, blank=True, default="")  # on older payslips. Nothing writes it now
    # computed. A payslip older than the hours has an amount without hours
    absences = money_field(default=0)
    overtime = money_field(default=0)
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
