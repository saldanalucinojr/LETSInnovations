from django.conf import settings
from django.db import models

from schools.models import School


class SchoolFile(models.Model):
    """One file in a school's staff library. The bytes live in the database: the web server's disk is erased on every deploy.
    Uploader name and role are kept so the row still reads right if the account is removed."""

    class Category(models.TextChoices):
        """The four folders. Who can open each one: selectors.FOLDER_ROLES."""
        ACADEMIC = "Academic"
        STUDENT_RECORDS = "Student Records"
        HR = "HR"
        ACCOUNTING = "Accounting"

    OLD_CATEGORIES = ("Forms", "Memos", "Reports", "Others")  # before the folders. Every staff member saw these, so they count as Academic

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="+")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    uploader_name = models.CharField(max_length=150)
    uploader_role = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=20, choices=Category.choices)
    size = models.PositiveIntegerField()
    data = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["school", "-id"])]
