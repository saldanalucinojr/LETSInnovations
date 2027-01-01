from decimal import Decimal

from rest_framework import serializers

from accounts.serializers import NamePartsFields, PresenceFields, compose_name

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


class LrnHolderSerializer(serializers.ModelSerializer):
    """What the super admin sees when looking for who holds an LRN."""

    school_name = serializers.CharField(source="school.name", read_only=True)
    school_status = serializers.CharField(source="school.status", read_only=True)
    login = serializers.CharField(source="user.email", read_only=True, default="")

    class Meta:
        model = Student
        fields = ["id", "name", "school_name", "school_status", "status", "login"]


class StudentPresence(PresenceFields):
    def presence_user(self, student):
        return student.user


class StudentTypeField(serializers.Serializer):
    """New student, Old student or Transferee in the current school year."""

    student_type = serializers.SerializerMethodField()
    transferred_from = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_transferred_from(self, student):
        return selectors.transferred_from(student)

    @extend_schema_field(serializers.CharField())
    def get_student_type(self, student):
        return selectors.student_type(student)


class StudentLoginField(serializers.Serializer):
    """An uploaded student has a log in, but no password until they ask the school for it."""

    has_password = serializers.SerializerMethodField()

    @extend_schema_field(serializers.BooleanField())
    def get_has_password(self, student):
        return bool(student.user_id) and student.user.has_usable_password()


class SchoolStudentSerializer(StudentTypeField, StudentLoginField, StudentPresence, StudentSerializer):
    class Meta(StudentSerializer.Meta):
        fields = [*StudentSerializer.Meta.fields, "has_password", "online", "last_active", "student_type", "transferred_from"]


class StudentWriteSerializer(NamePartsFields):
    student_no = serializers.CharField(max_length=32)
    grade = serializers.ChoiceField(choices=GRADE_LEVELS, required=False, allow_blank=True)
    guardian_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    guardian_phone = serializers.RegexField(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", max_length=40, required=False, allow_blank=True,
                                            error_messages={"invalid": "Enter a phone number, like +63 912 345 6789."})
    status = serializers.ChoiceField(choices=Student.Status.choices, required=False)

    def validate_student_no(self, value):
        value = value.strip()
        if selectors.student_no_taken(self.context["school_id"], value, exclude_id=self.context.get("student_id")):
            raise serializers.ValidationError("Another student in this school already has this LRN.")
        return value

    def validate(self, attrs):
        compose_name(attrs, creating=not self.context.get("student_id"))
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


class RegistrarStudentSerializer(StudentTypeField, StudentLoginField, StudentPresence, TeacherStudentSerializer):
    """Adds whether a parent is linked, so the registrar is told before moving a child to another parent,
    and the log in username, because the registrar gives students their passwords."""

    login = serializers.CharField(source="user.email", read_only=True, default="")
    parent = serializers.IntegerField(source="parent_id", read_only=True, default=None)

    class Meta(TeacherStudentSerializer.Meta):
        fields = [*TeacherStudentSerializer.Meta.fields, "login", "has_password", "parent", "online", "last_active", "student_type", "transferred_from"]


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
        fields = ["id", "receipt", "student_id", "student_name", "student_no", "items", "amount", "method", "note", "reference",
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
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")

    def validate_student(self, value):
        student = selectors.find_active_student(self.context["school_id"], value)
        if student is None:
            raise serializers.ValidationError("Choose an active student from this school.")
        return student


class VoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200)
