from django.db import models
from django.db.models.functions import Lower


class School(models.Model):
    """The tenant. Every tenant-owned model points here."""

    class Plan(models.TextChoices):
        TRIAL = "Trial"
        STANDARD = "Standard"

    class Status(models.TextChoices):
        ACTIVE = "Active"
        SUSPENDED = "Suspended"

    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, blank=True, default="")  # the school's contact address; not a login
    phone = models.CharField(max_length=30, blank=True, default="")  # the school's contact number
    plan = models.CharField(max_length=20, choices=Plan.choices, default=Plan.TRIAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    last_receipt_no = models.PositiveIntegerField(default=0)  # per-school receipt counter, bumped under a row lock
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(Lower("name"), name="unique_school_name_ci")]

    def __str__(self):
        return self.name
