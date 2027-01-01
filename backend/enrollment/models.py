from django.conf import settings
from django.db import models

from accounts.models import ChosenLogin
from schools.models import School

DOCUMENTS = ["PSA birth certificate", "Report card (Form 138)", "Certificate of good moral character", "ID photo"]
NO_LRN_GRADES = ("K-1", "K-2")  # new kindergarten pupils may not have an LRN yet
NEW_STUDENT_GRADES = ("K-1", "K-2", "Grade 1", "Grade 7", "Grade 11")  # the first year of a school level; same list as frontend/js/enroll-fields.js
STRAND_GRADES = ("Grade 11", "Grade 12")


class EnrollmentInfo(models.Model):
    """The details an application and an enrolled student share. The fields a Student already has are not repeated here."""

    class Kind(models.TextChoices):
        NEW = "New student"
        TRANSFEREE = "Transferee"
        OLD = "Old student"  # studied here before. Only one who registers signed in is matched to their record: see Application.student

    class Sex(models.TextChoices):
        MALE = "Male"
        FEMALE = "Female"

    kind = models.CharField(max_length=20, choices=Kind.choices, blank=True, default="")
    name_extension = models.CharField(max_length=10, blank=True, default="")
    birth_date = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=10, choices=Sex.choices, blank=True, default="")
    birth_place = models.CharField(max_length=150, blank=True, default="")
    mother_tongue = models.CharField(max_length=50, blank=True, default="")
    lrn = models.CharField(max_length=12, blank=True, default="")
    strand = models.CharField(max_length=50, blank=True, default="")
    previous_school = models.CharField(max_length=150, blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")  # street
    barangay = models.CharField(max_length=100, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    province = models.CharField(max_length=100, blank=True, default="")
    email = models.EmailField(max_length=254, blank=True, default="")
    father_name = models.CharField(max_length=150, blank=True, default="")
    father_phone = models.CharField(max_length=40, blank=True, default="")
    mother_name = models.CharField(max_length=150, blank=True, default="")
    mother_phone = models.CharField(max_length=40, blank=True, default="")
    guardian_relationship = models.CharField(max_length=50, blank=True, default="")
    documents = models.JSONField(default=list, blank=True)  # the DOCUMENTS staff have received
    # Who agreed to the privacy notice. Written once, when the form is sent.
    consent_name = models.CharField(max_length=150, blank=True, default="")
    consent_role = models.CharField(max_length=20, blank=True, default="")
    consent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


def kinds_for(grade, on_record=False):
    """How a student of this grade level can be registered. Someone new to the school is a new student in the first year
    of a level and a transferee in any other. Staff may record someone already on record as any of the three."""
    kind = EnrollmentInfo.Kind
    if on_record:
        return [kind.NEW, kind.TRANSFEREE, kind.OLD]
    return [kind.NEW if grade in NEW_STUDENT_GRADES else kind.TRANSFEREE]


SHARED_FIELDS = [f.name for f in EnrollmentInfo._meta.local_fields]


class Application(EnrollmentInfo, ChosenLogin):
    """A registration sent from a school's public form. Not a student until that school's staff approve it.
    An old student has a log in already, so theirs has no username and password."""

    class Status(models.TextChoices):
        PENDING = "Pending"
        REJECTED = "Rejected"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="applications")
    # Set when an old student registers signed in, for a higher grade level. Approval then updates this record and adds no new one.
    student = models.ForeignKey("cashier.Student", null=True, blank=True, on_delete=models.CASCADE, related_name="applications")
    transaction_no = models.CharField(max_length=6, editable=False)  # six random digits the family quotes to the school
    name = models.CharField(max_length=150)
    first_name = models.CharField(max_length=70)
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70)
    grade = models.CharField(max_length=50)
    contact_number = models.CharField(max_length=40)
    guardian_name = models.CharField(max_length=150)
    guardian_phone = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reason = models.CharField(max_length=300, blank=True, default="")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    school_year = models.CharField(max_length=9, blank=True, default="")  # the year registration was for when this was sent

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["school", "status"])]
        constraints = [models.UniqueConstraint(fields=["school", "transaction_no"], name="unique_transaction_no_per_school")]

    def __str__(self):
        return f"{self.name} ({self.status})"


class StudentDetails(EnrollmentInfo):
    """The extra details of an enrolled student. The school is the student's school."""

    student = models.OneToOneField("cashier.Student", on_delete=models.CASCADE, related_name="details")
    # The latest approved registration. The application itself is removed on approval.
    enrolled_at = models.DateTimeField(null=True, blank=True)
    enrolled_year = models.CharField(max_length=9, blank=True, default="")
    enrolled_grade = models.CharField(max_length=50, blank=True, default="")
    enrolled_transaction_no = models.CharField(max_length=6, blank=True, default="")
    # The school a transferee came from, kept once they are recorded as an old student.
    transferred_from = models.CharField(max_length=150, blank=True, default="", db_default="")
