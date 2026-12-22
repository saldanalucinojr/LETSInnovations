from decimal import Decimal

from rest_framework import serializers

from accounts import selectors as accounts_selectors
from accounts.serializers import LoginIdField, full_name

from . import selectors
from drf_spectacular.utils import extend_schema_field

from .models import GRADE_LEVELS, Payment, PaymentLine, Student


class SectionFields(serializers.ModelSerializer):
    """Adds the section a student sits in to a student's output."""

    section_name = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_section_name(self, obj):
        return f"{obj.section.grade_level} {obj.section.name}" if obj.section_id else ""


class StudentSerializer(SectionFields):
    total_paid = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, default="0.00")
    login = serializers.CharField(source="user.email", read_only=True, default="")
    user_id = serializers.IntegerField(read_only=True, default=None)
    parent = serializers.IntegerField(source="parent_id", read_only=True, default=None)

    class Meta:
        model = Student
        fields = ["id", "student_no", "name", "first_name", "middle_name", "last_name", "contact_number", "grade", "guardian_name", "guardian_phone", "status", "total_paid", "login", "user_id", "parent", "section", "section_name"]


class StudentWriteSerializer(serializers.Serializer):
    student_no = serializers.CharField(max_length=32)
    name = serializers.CharField(max_length=150, required=False)  # or the three parts below, which build it
    first_name = serializers.CharField(max_length=70, required=False)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False)
    contact_number = serializers.RegexField(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", max_length=40, required=False, allow_blank=True,
                                            error_messages={"invalid": "Enter a phone number, like +63 912 345 6789."})
    grade = serializers.ChoiceField(choices=GRADE_LEVELS, required=False, allow_blank=True)
    guardian_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    guardian_phone = serializers.RegexField(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", max_length=40, required=False, allow_blank=True,
                                            error_messages={"invalid": "Enter a phone number, like +63 912 345 6789."})
    status = serializers.ChoiceField(choices=Student.Status.choices, required=False)

    def validate_student_no(self, value):
        value = value.strip()
        if selectors.student_no_taken(self.context["school_id"], value, exclude_id=self.context.get("student_id")):
            raise serializers.ValidationError("Another student in this school already has this number.")
        return value

    def validate(self, attrs):
        if {"first_name", "middle_name", "last_name"} & attrs.keys():
            missing = {k: "This field is required." for k in ("first_name", "last_name") if not attrs.get(k)}
            if missing:
                raise serializers.ValidationError(missing)
            attrs.setdefault("middle_name", "")
            attrs["name"] = full_name(attrs["first_name"], attrs["middle_name"], attrs["last_name"])
        elif "name" not in attrs and not self.context.get("student_id"):
            raise serializers.ValidationError({k: "This field is required." for k in ("first_name", "last_name")})
        if "grade" in attrs and "section" not in attrs and self.context.get("student_id"):
            old = Student.objects.filter(pk=self.context["student_id"]).select_related("section").first()
            if old and old.section_id and old.section.grade_level != attrs["grade"]:
                attrs["section"] = None  # a new grade level leaves the old grade's section
        return attrs


class GradeLevelSerializer(serializers.Serializer):
    grade = serializers.ChoiceField(choices=GRADE_LEVELS)


class TeacherStudentSerializer(SectionFields):
    """What a teacher sees of a student. No money and no log in details."""

    class Meta:
        model = Student
        fields = ["id", "student_no", "name", "first_name", "middle_name", "last_name", "contact_number", "grade", "guardian_name", "guardian_phone", "status", "section", "section_name"]


class StaffStudentWriteSerializer(StudentWriteSerializer):
    """What the school admin may send: the student's details, plus the section. Registrars and cashiers cannot set it."""

    section = serializers.IntegerField(required=False, allow_null=True)

    def validate_section(self, value):
        if value is None:
            return None
        from academics.models import Section

        section = Section.objects.filter(school_id=self.context["school_id"], pk=value).first()
        if section is None:
            raise serializers.ValidationError("Choose a section of this school.")
        return section

    def validate(self, attrs):
        section = attrs.get("section")
        if section:  # a section belongs to one grade level, so the student must be in that grade
            grade = attrs["grade"] if "grade" in attrs else (Student.objects.filter(pk=self.context.get("student_id")).values_list("grade", flat=True).first() or "")
            if grade != section.grade_level:
                raise serializers.ValidationError({"section": f"{section.grade_level} {section.name} is a section of {section.grade_level}. Set the student's grade level to {section.grade_level} first."})
        return super().validate(attrs)


class SchoolStudentWriteSerializer(StaffStudentWriteSerializer):
    """What a school admin may send: the student's details, plus an optional log in name for the student."""

    login = LoginIdField(required=False)

    def validate_login(self, value):
        if accounts_selectors.email_taken(value):
            raise serializers.ValidationError("That email or username already belongs to another user. Use a different one.")
        return value


class PaymentLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentLine
        fields = ["category", "description", "amount"]


class PaymentSerializer(serializers.ModelSerializer):
    receipt = serializers.CharField(read_only=True)
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.CharField(source="student.name", read_only=True)
    student_no = serializers.CharField(source="student.student_no", read_only=True)
    received_by = serializers.CharField(source="received_by.name", read_only=True, default="")
    items = PaymentLineSerializer(source="lines", many=True, read_only=True)

    class Meta:
        model = Payment
        fields = ["id", "receipt", "student_id", "student_name", "student_no", "items", "amount", "method", "note",
                  "status", "received_by", "created_at", "void_reason"]


class PaymentItemWriteSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Payment.Category.choices)
    description = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))


class PaymentWriteSerializer(serializers.Serializer):
    student = serializers.IntegerField()
    items = PaymentItemWriteSerializer(many=True, allow_empty=False, max_length=20)
    method = serializers.ChoiceField(choices=Payment.Method.choices, default=Payment.Method.CASH)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")

    def validate_student(self, value):
        student = selectors.find_active_student(self.context["school_id"], value)
        if student is None:
            raise serializers.ValidationError("Choose an active student from this school.")
        return student


class VoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200)
