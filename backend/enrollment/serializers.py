from datetime import date

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from academics.models import Section
from accounts.serializers import NewPasswordField, PasswordSerializer, full_name, phone_field
from cashier.models import GRADE_LEVELS
from cashier.selectors import lrns_active_elsewhere

from . import selectors
from .models import DOCUMENTS, NO_LRN_GRADES, SHARED_FIELDS, STRAND_GRADES, Application, EnrollmentInfo, StudentDetails, kinds_for


NEW_KINDS = [c for c in EnrollmentInfo.Kind.choices if c[0] != EnrollmentInfo.Kind.OLD]
LRN = r"^[0-9]{12}$"
LRN_HELP = "The LRN has 12 digits. It is on the report card."


def check_kind(kind, grade, on_record=False):
    allowed = kinds_for(grade, on_record)
    if kind and grade and kind not in allowed:
        raise serializers.ValidationError({"kind": f"A student in {grade} is registered as {' or '.join(allowed)}."})


def age_on(born, today):
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class InfoFields(serializers.Serializer):
    """Input rules for the shared details. All optional here; the application makes some of them required."""

    kind = serializers.ChoiceField(choices=EnrollmentInfo.Kind.choices, required=False, allow_blank=True)
    name_extension = serializers.CharField(max_length=10, required=False, allow_blank=True)
    birth_date = serializers.DateField(required=False, allow_null=True)
    sex = serializers.ChoiceField(choices=EnrollmentInfo.Sex.choices, required=False, allow_blank=True)
    birth_place = serializers.CharField(max_length=150, required=False, allow_blank=True)
    mother_tongue = serializers.CharField(max_length=50, required=False, allow_blank=True)
    lrn = serializers.RegexField(LRN, required=False, allow_blank=True, error_messages={"invalid": LRN_HELP})
    strand = serializers.CharField(max_length=50, required=False, allow_blank=True)
    previous_school = serializers.CharField(max_length=150, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    barangay = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    province = serializers.CharField(max_length=100, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    father_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    father_phone = phone_field()
    mother_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    mother_phone = phone_field()
    guardian_relationship = serializers.CharField(max_length=50, required=False, allow_blank=True)

    def validate_birth_date(self, value):
        today = timezone.localdate()
        if value and not (date(today.year - 100, 1, 1) <= value < today):
            raise serializers.ValidationError("Enter the student's real birth date.")
        return value


class _Documents(serializers.Serializer):
    documents = serializers.ListField(child=serializers.ChoiceField(choices=DOCUMENTS), required=False, max_length=len(DOCUMENTS))


class ApplicationFields(InfoFields):
    kind = serializers.ChoiceField(choices=NEW_KINDS, error_messages={"invalid_choice": "Old students log in first, then register from their own dashboard."})
    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    birth_date = serializers.DateField()
    sex = serializers.ChoiceField(choices=EnrollmentInfo.Sex.choices)
    birth_place = serializers.CharField(max_length=150)
    mother_tongue = serializers.CharField(max_length=50)
    grade = serializers.ChoiceField(choices=GRADE_LEVELS)
    address = serializers.CharField(max_length=300)
    barangay = serializers.CharField(max_length=100)
    city = serializers.CharField(max_length=100)
    province = serializers.CharField(max_length=100)
    contact_number = phone_field(required=True)
    guardian_name = serializers.CharField(max_length=150)
    guardian_relationship = serializers.CharField(max_length=50)
    guardian_phone = phone_field()

    def validate(self, data):
        now = lambda k: data.get(k, getattr(self.instance, k, ""))
        data["name"] = full_name(now("first_name"), now("middle_name"), now("last_name"))
        if now("grade") not in STRAND_GRADES:
            data["strand"] = ""
        if not now("lrn") and now("grade") not in NO_LRN_GRADES:  # it becomes the student number
            raise serializers.ValidationError({"lrn": LRN_HELP})
        if now("kind") != EnrollmentInfo.Kind.OLD:  # an old student may enter any grade level
            check_kind(now("kind"), now("grade"))
        if now("kind") == EnrollmentInfo.Kind.TRANSFEREE and not now("previous_school"):
            raise serializers.ValidationError({"previous_school": "Enter the school the student comes from."})
        return data


class ApplicationSubmitSerializer(PasswordSerializer, ApplicationFields):
    """What the public form sends. Staff fields such as documents or status are not accepted here.
    The student chooses a password only: they log in with the LRN."""

    consent = serializers.BooleanField()
    consent_name = serializers.CharField(max_length=150)

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Agree to the privacy notice to send the form.")
        return value

    def validate(self, data):
        data = super().validate(data)
        data.pop("consent")
        data["consent_role"] = "Parent or guardian" if age_on(data["birth_date"], timezone.localdate()) < 18 else "Student"
        return data


class ReturningSubmitSerializer(serializers.Serializer):
    """An old student registering for a higher grade level, signed in. They choose the grade level and tick the box.
    Everything else comes from context["student"], their own record, whatever else was sent."""

    grade = serializers.ChoiceField(choices=GRADE_LEVELS)
    consent = serializers.BooleanField()

    validate_consent = ApplicationSubmitSerializer.validate_consent

    def validate_grade(self, value):
        if value not in selectors.grades_open_to(self.context["student"].grade):
            raise serializers.ValidationError("Choose the next grade level, or the one after it.")
        return value

    def validate(self, data):
        student, grade = self.context["student"], data["grade"]
        # What the school has no record of stays blank: the student cannot type it here.
        record = {k: v for k, v in selectors.returning_record(student).items() if not k.startswith("consent")}
        if not record["lrn"] and grade not in NO_LRN_GRADES:  # approval needs it
            raise serializers.ValidationError({"lrn": "The school has no LRN on record for you. Ask the school office to add it."})
        return {**record, "grade": grade, "strand": record["strand"] if grade in STRAND_GRADES else "",
                "kind": EnrollmentInfo.Kind.OLD, "student": student,
                "consent_name": record["name"], "consent_role": "Student"}  # they tick the box themselves


class ApplicationUpdateSerializer(_Documents, ApplicationFields):
    """Staff corrections before the decision."""

    kind = serializers.ChoiceField(choices=EnrollmentInfo.Kind.choices)

    def validate_kind(self, value):
        if (value == EnrollmentInfo.Kind.OLD) != bool(self.instance.student_id):
            raise serializers.ValidationError("Only a student who registered from their own dashboard is an old student.")
        return value


class DetailsUpdateSerializer(_Documents, InfoFields):
    """context["grade"] is the grade level the student is in now."""

    def validate(self, data):
        check_kind(data.get("kind"), self.context["grade"], on_record=True)
        return data


class ApplicationSerializer(serializers.ModelSerializer):
    decided_by = serializers.CharField(source="decided_by.name", read_only=True, default="")
    current_grade = serializers.CharField(source="student.grade", read_only=True, default="")  # old students only
    has_password = serializers.BooleanField(read_only=True, help_text="They chose a password on the form. It is never shown.")

    class Meta:
        model = Application
        fields = ["id", "current_grade", "transaction_no", "status", "reason", "decided_by", "decided_at", "created_at", "name", "first_name", "middle_name", "last_name", "grade",
                  "contact_number", "guardian_name", "guardian_phone", "username", "has_password", *SHARED_FIELDS]


class ApplicationReviewSerializer(ApplicationSerializer):
    """One application, with what staff need to decide on it."""

    duplicates = serializers.SerializerMethodField()
    active_elsewhere = serializers.SerializerMethodField(help_text="Another school has this LRN active, so it cannot be approved yet.")

    class Meta(ApplicationSerializer.Meta):
        fields = [*ApplicationSerializer.Meta.fields, "duplicates", "active_elsewhere"]

    @extend_schema_field(serializers.BooleanField())
    def get_active_elsewhere(self, obj):
        return not obj.student_id and bool(lrns_active_elsewhere(obj.school, {obj.lrn} - {""}))

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_duplicates(self, obj):
        return selectors.duplicates_of(obj)


class SectionSerializer(serializers.Serializer):
    """Only the school admin may choose the section."""

    section = serializers.IntegerField(required=False, allow_null=True)

    def validate_section(self, value):
        if value is None:
            return None
        section = Section.objects.filter(school_id=self.context["school_id"], pk=value).first()
        if section is None:
            raise serializers.ValidationError("Choose a section of this school.")
        return section


class ApprovedPasswordSerializer(serializers.Serializer):
    """Staff may type another password when they approve. Left out, the student keeps the one they chose on the form."""

    password = NewPasswordField(required=False)

    def validate(self, data):
        if not data.get("password") and not self.context["registration"].password:
            raise serializers.ValidationError({"password": "Type a password for their log in."})
        return data


class AdminApproveSerializer(SectionSerializer, ApprovedPasswordSerializer):
    """What the school admin may send. A registrar's section is ignored."""


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class StudentDetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentDetails
        fields = SHARED_FIELDS
        read_only_fields = fields


class UploadedStudentSerializer(serializers.Serializer):
    """One line of the student list a school uploads."""

    lrn = serializers.RegexField(LRN, allow_blank=True, default="", error_messages={"invalid": "The LRN needs 12 digits."})
    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, allow_blank=True, default="")
    name_extension = serializers.CharField(max_length=10, allow_blank=True, default="")
    grade = serializers.ChoiceField(choices=GRADE_LEVELS, error_messages={"invalid_choice": "Write K-1, K-2, or Grade 1 to Grade 12."})
    section = serializers.CharField(max_length=60, allow_blank=True, default="")
    birth_date = serializers.DateField(input_formats=["iso-8601", "%m/%d/%Y"], allow_null=True, default=None,
                                       error_messages={"invalid": "Write it as year-month-day, like 2018-03-04."})
    sex = serializers.ChoiceField(choices=EnrollmentInfo.Sex.choices, allow_blank=True, default="", error_messages={"invalid_choice": "Write Male or Female."})
    guardian_name = serializers.CharField(max_length=150, allow_blank=True, default="")
    guardian_phone = phone_field()
    address = serializers.CharField(max_length=300, allow_blank=True, default="")

    validate_birth_date = InfoFields.validate_birth_date

    def validate(self, data):
        data["name"] = full_name(data["first_name"], data["middle_name"], data["last_name"])
        if not data["lrn"] and data["grade"] not in NO_LRN_GRADES:
            raise serializers.ValidationError({"lrn": "Enter it. Only K-1 and K-2 may leave it empty."})
        return data


class StudentUploadSerializer(serializers.Serializer):
    students = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=2000,
                                     error_messages={"max_length": "Upload up to 2,000 students at a time.", "min_length": "The list has no students."})
    save = serializers.BooleanField(default=False, help_text="false only checks the list and saves nothing.")
    consent = serializers.BooleanField(default=False, help_text="The school has permission from the students or their parents. Needed to save.")

    def validate(self, data):
        if data["save"] and not data["consent"]:
            raise serializers.ValidationError({"consent": "Tick the box to confirm that the school has permission to upload these details."})
        return data


class StudentUploadResultSerializer(serializers.Serializer):
    added = serializers.IntegerField()
    on_file = serializers.ListField(child=serializers.IntegerField(), help_text="Positions, counted from 0, of the students already in the system. They are skipped.")
    elsewhere = serializers.ListField(child=serializers.IntegerField(), help_text="Positions of the students whose LRN is still active at another school. They are skipped.")
    new_sections = serializers.ListField(child=serializers.CharField())


class GivenPasswordSerializer(serializers.Serializer):
    login = serializers.CharField()
    password = serializers.CharField(help_text="Shown this once. It cannot be read again.")
