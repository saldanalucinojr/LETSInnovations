from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from schools.models import School


GRADE_LEVELS = ["K-1", "K-2", *(f"Grade {n}" for n in range(1, 13))]  # same list as frontend/js/grades.js


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "Active"
        INACTIVE = "Inactive"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="students")
    student_no = models.CharField(max_length=32)
    name = models.CharField(max_length=150)  # what is shown everywhere
    first_name = models.CharField(max_length=70, blank=True, default="")
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70, blank=True, default="")
    contact_number = models.CharField(max_length=40, blank=True, default="")
    grade = models.CharField(max_length=50, blank=True)
    guardian_name = models.CharField(max_length=150, blank=True)
    guardian_phone = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    # The student's own log in, if the school gave one. A parent account sees the students pointing at it.
    # shortcut: one parent account per student, add a many-to-many when a student needs two parent logins.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="student_record")
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    # The section the student sits in. It decides which timetable the student and their parent see.
    section = models.ForeignKey("academics.Section", null=True, blank=True, on_delete=models.SET_NULL, related_name="students")

    class Meta:
        ordering = ["name", "id"]
        constraints = [models.UniqueConstraint(Lower("student_no"), "school", name="unique_student_no_per_school_ci")]

    def __str__(self):
        return f"{self.student_no} {self.name}"


class Payment(models.Model):
    """Money received at the counter. Never edited or deleted: a mistake is voided, so the books keep the trail."""

    class Category(models.TextChoices):
        TUITION_FEE = "Tuition Fee"
        ENROLLMENT_FEE = "Enrollment Fee"
        REGISTRATION_FEE = "Registration Fee"
        MISCELLANEOUS_FEE = "Miscellaneous Fee"
        SCIENCE_LABORATORY_FEE = "Science Laboratory Fee"
        COMPUTER_LABORATORY_FEE = "Computer Laboratory Fee"
        LIBRARY_FEE = "Library Fee"
        MEDICAL_FEE = "Medical Fee"
        STUDENT_ID_FEE = "Student ID Fee"
        STUDENT_INSURANCE = "Student Insurance"
        SCHOOL_DEVELOPMENT_FEE = "School Development Fee"
        TECHNOLOGY_FEE = "Technology Fee"
        GUIDANCE_FEE = "Guidance Fee"
        SPORTS_FEE = "Sports Fee"
        INTERNET_FEE = "Internet Fee"
        SCHOOL_UNIFORM = "School Uniform"
        PE_UNIFORM = "PE Uniform"
        TEXTBOOKS = "Textbooks"
        LEARNING_MODULES = "Learning Modules"
        SCHOOL_SUPPLIES = "School Supplies"
        SCHOOL_ACTIVITIES = "School Activities"
        GRADUATION_FEE = "Graduation Fee"
        RECOGNITION_FEE = "Recognition Fee"
        EDUCATIONAL_FIELD_TRIP = "Educational Field Trip"
        SCHOOL_TRANSPORTATION = "School Transportation"
        SCHOOL_PUBLICATION_FEE = "School Publication Fee"
        COMPETITION_FEE = "Competition Fee"
        OTHER = "Other"

    class Method(models.TextChoices):
        CASH = "Cash"
        GCASH = "GCash"
        MAYA = "Maya"
        BANK = "Bank transfer"
        EWALLET = "E-Wallet"
        CARD = "Card"  # no longer offered at the counter; kept so old receipts stay valid

    class Status(models.TextChoices):
        POSTED = "Posted"
        VOIDED = "Voided"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="payments")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="payments")
    receipt_no = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)  # receipt total = sum of its lines
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.CASH)
    note = models.CharField(max_length=200, blank=True)  # who paid in cash, when it was not the student
    reference = models.CharField(max_length=60, blank=True, default="")  # the GCash, Maya or bank reference number
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.POSTED)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["school", "receipt_no"], name="unique_receipt_no_per_school"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
        ]

    @property
    def receipt(self):
        return f"R-{self.receipt_no:06d}"


class PaymentLine(models.Model):
    """One item on a receipt, for example Uniform (PE shirt). The receipt total is the sum of its lines."""

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="lines")
    category = models.CharField(max_length=40, choices=Payment.Category.choices)
    description = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="payment_line_amount_positive")]
