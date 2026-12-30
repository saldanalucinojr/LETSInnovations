from django.db import models
from django.db.models.functions import Lower
from django.utils.text import slugify


class School(models.Model):
    """The tenant. Every tenant-owned model points here."""

    class Product(models.TextChoices):
        SIS = "SIS", "School Information System"
        ACCOUNTING = "Accounting", "Accounting System"

    class Plan(models.TextChoices):
        TRIAL = "Trial"
        STANDARD = "Standard"

    class Status(models.TextChoices):
        ACTIVE = "Active"
        SUSPENDED = "Suspended"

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
    last_receipt_no = models.PositiveIntegerField(default=0)  # per-school receipt counter, bumped under a row lock
    slug = models.SlugField(max_length=80, unique=True, editable=False)  # names the school in its registration link; never changes, so printed links keep working
    registration_open = models.BooleanField(default=False)  # the public student registration form
    employee_registration_open = models.BooleanField(default=False, db_default=False)  # the public employee form of the Accounting System
    # The school year registration is for, such as 2027-2028. Blank means the current school year.
    enrollment_year = models.CharField(max_length=9, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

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
