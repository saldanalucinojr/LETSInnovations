from datetime import timedelta

from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.text import slugify


class School(models.Model):
    """The tenant. Every tenant-owned model points here."""

    class Product(models.TextChoices):
        SIS = "SIS", "School Information System"
        ACCOUNTING = "Accounting", "Accounting System"

    class Plan(models.TextChoices):
        TRIAL = "Trial"
        STARTER = "Starter"  # Accounting System only
        BASIC = "Basic"  # School Information System only
        STANDARD = "Standard"

    class Status(models.TextChoices):
        ACTIVE = "Active"
        SUSPENDED = "Suspended"

    class PayrollDays(models.IntegerChoices):
        FIVE = 261, "Monday to Friday"
        SIX = 313, "Monday to Saturday"

    product = models.CharField(max_length=20, choices=Product.choices, default=Product.SIS)  # the one system its users may open; set at registration, never changed
    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, blank=True, default="")  # the school's contact address; not a login
    phone = models.CharField(max_length=30, blank=True, default="")  # the school's telephone number
    tin = models.CharField(max_length=20, blank=True, default="")  # Tax Identification Number
    address = models.CharField(max_length=255, blank=True, default="")  # street
    barangay = models.CharField(max_length=100, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    province = models.CharField(max_length=100, blank=True, default="")
    plan = models.CharField(max_length=20, choices=Plan.choices, default=Plan.TRIAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    trial_ends_on = models.DateField(null=True, blank=True)  # Accounting System only: the last day of the Trial
    upgrade_requested_at = models.DateTimeField(null=True, blank=True)  # the school asked for the Standard plan
    unseen = models.BooleanField(default=False, db_default=False)  # registered by themselves; the super admin has not looked yet
    last_receipt_no = models.PositiveIntegerField(default=0)  # per-school receipt counter, bumped under a row lock
    slug = models.SlugField(max_length=80, unique=True, editable=False)  # names the school in its registration link; never changes, so printed links keep working
    registration_open = models.BooleanField(default=False)  # the public student registration form
    employee_registration_open = models.BooleanField(default=False, db_default=False)  # the public employee form of the Accounting System
    teacher_registration_open = models.BooleanField(default=False, db_default=False)  # the public teacher form of the School Information System
    # The school year registration is for, such as 2027-2028. Blank means the current school year.
    enrollment_year = models.CharField(max_length=9, blank=True, default="")
    # Work days in a year, for the daily rate on a payroll of the Accounting System.
    payroll_days = models.PositiveSmallIntegerField(choices=PayrollDays.choices, default=PayrollDays.FIVE, db_default=PayrollDays.FIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)  # in the super admin's Trash since then; nobody of the school can log in
    backed_up_at = models.DateTimeField(null=True, blank=True, editable=False)  # when the super admin last downloaded its data

    is_demo = models.BooleanField(default=False, db_default=False, editable=False)  # a visitor's sample school: hidden from the super admin, erased after a day

    PLANS = {Product.SIS: (Plan.TRIAL, Plan.BASIC, Plan.STANDARD), Product.ACCOUNTING: (Plan.TRIAL, Plan.STARTER, Plan.STANDARD)}
    TRIAL_DAYS = 30
    TRASH_DAYS = 30

    @property
    def usable(self):
        """Neither suspended nor in the Trash."""
        return self.status == self.Status.ACTIVE and self.deleted_at is None

    @property
    def erasable_at(self):
        """When Delete forever opens."""
        return self.deleted_at and self.deleted_at + timedelta(days=self.TRASH_DAYS)

    @property
    def limited(self):
        """On a Trial of the Accounting System, which ends. The School Information System has no such limit."""
        return self.product == self.Product.ACCOUNTING and self.plan == self.Plan.TRIAL

    @property
    def trial_over(self):
        return self.limited and self.trial_ends_on is not None and timezone.localdate() > self.trial_ends_on

    @property
    def accounting_forms_open(self):
        """The online registration forms of the Accounting System have no switch: they stop only with the account."""
        return self.usable and not self.trial_over

    @property
    def trial_days_left(self):
        if not self.limited or self.trial_ends_on is None:
            return None
        return max((self.trial_ends_on - timezone.localdate()).days, 0)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(Lower("name"), "product", name="unique_school_name_per_product_ci")]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:70] or "school"
            self.slug, n = base, 2
            while School.objects.filter(slug=self.slug).exists():
                self.slug, n = f"{base}-{n}", n + 1
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class SchoolLogo(models.Model):
    """Kept apart from School so loading a school never drags the image along."""

    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="logo")
    content_type = models.CharField(max_length=20)
    data = models.BinaryField()


class PlanPrice(models.Model):
    """What a paid plan costs and includes. The super admin edits these four rows; they are for billing and lock nothing."""

    class Period(models.TextChoices):
        MONTH = "month"
        YEAR = "year"

    product = models.CharField(max_length=20, choices=School.Product.choices, editable=False)
    plan = models.CharField(max_length=20, choices=School.Plan.choices, editable=False)
    title = models.CharField(max_length=60)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    period = models.CharField(max_length=5, choices=Period.choices)
    features = models.JSONField(default=list)  # one short line each
    setup_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)  # paid once, such as for the printer
    recommended = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["product", "plan"], name="one_price_per_plan")]
