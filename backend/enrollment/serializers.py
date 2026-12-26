from datetime import date

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from academics.models import Section
from accounts.serializers import full_name, phone_field
from cashier.models import GRADE_LEVELS

from . import selectors
from .models import DOCUMENTS, SHARED_FIELDS, STRAND_GRADES, Application, EnrollmentInfo, StudentDetails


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
    lrn = serializers.RegexField(r"^[0-9]{12}$", required=False, allow_blank=True, error_messages={"invalid": "The LRN has 12 digits. Leave it blank if the student has none yet."})
    strand = serializers.CharField(max_length=50, required=False, allow_blank=True)
    previous_school = serializers.CharField(max_length=150, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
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
    kind = serializers.ChoiceField(choices=EnrollmentInfo.Kind.choices)
    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    birth_date = serializers.DateField()
    sex = serializers.ChoiceField(choices=EnrollmentInfo.Sex.choices)
    birth_place = serializers.CharField(max_length=150)
    mother_tongue = serializers.CharField(max_length=50)
    grade = serializers.ChoiceField(choices=GRADE_LEVELS)
    address = serializers.CharField(max_length=300)
    contact_number = phone_field(required=True)
    guardian_name = serializers.CharField(max_length=150)
    guardian_relationship = serializers.CharField(max_length=50)
    guardian_phone = phone_field(required=True)

    def validate(self, data):
        now = lambda k: data.get(k, getattr(self.instance, k, ""))
        data["name"] = full_name(now("first_name"), now("middle_name"), now("last_name"))
        if now("grade") not in STRAND_GRADES:
            data["strand"] = ""
        if now("kind") == EnrollmentInfo.Kind.TRANSFEREE and not now("previous_school"):
            raise serializers.ValidationError({"previous_school": "Enter the school the student comes from."})
        return data


class ApplicationSubmitSerializer(ApplicationFields):
    """What the public form sends. Staff fields such as documents or status are not accepted here."""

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


class ApplicationUpdateSerializer(_Documents, ApplicationFields):
    """Staff corrections before the decision."""


class DetailsUpdateSerializer(_Documents, InfoFields):
    pass


class ApplicationSerializer(serializers.ModelSerializer):
    decided_by = serializers.CharField(source="decided_by.name", read_only=True, default="")

    class Meta:
        model = Application
        fields = ["id", "status", "reason", "decided_by", "decided_at", "created_at", "name", "first_name", "middle_name", "last_name", "grade",
                  "contact_number", "guardian_name", "guardian_phone", *SHARED_FIELDS]


class ApplicationReviewSerializer(ApplicationSerializer):
    """One application, with what staff need to decide on it."""

    suggested_no = serializers.SerializerMethodField()
    duplicates = serializers.SerializerMethodField()

    class Meta(ApplicationSerializer.Meta):
        fields = [*ApplicationSerializer.Meta.fields, "suggested_no", "duplicates"]

    @extend_schema_field(serializers.CharField())
    def get_suggested_no(self, obj):
        return selectors.suggest_student_no(obj.school_id)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_duplicates(self, obj):
        return selectors.duplicates_of(obj)


class ApproveSerializer(serializers.Serializer):
    student_no = serializers.CharField(max_length=32)

    def validate_student_no(self, value):
        if selectors.student_no_taken(self.context["school_id"], value):
            raise serializers.ValidationError("Another student in this school already has this number.")
        return value


class AdminApproveSerializer(ApproveSerializer):
    """Only the school admin may choose the section."""

    section = serializers.IntegerField(required=False, allow_null=True)

    def validate_section(self, value):
        if value is None:
            return None
        section = Section.objects.filter(school_id=self.context["school_id"], pk=value).first()
        if section is None:
            raise serializers.ValidationError("Choose a section of this school.")
        return section


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class StudentDetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentDetails
        fields = SHARED_FIELDS
        read_only_fields = fields
