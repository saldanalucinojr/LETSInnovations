import re

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from . import selectors
from decimal import Decimal

from cashier.models import GRADE_LEVELS, Student

from .models import Section, SectionSubject, SchoolYear, Subject, TimetableSlot


class YearSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolYear
        fields = ["id", "name", "is_current", "is_closed"]


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ["id", "name"]


class SectionSubjectSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    teacher_name = serializers.CharField(source="teacher.name", read_only=True, default=None)

    class Meta:
        model = SectionSubject
        fields = ["id", "subject", "subject_name", "teacher", "teacher_name"]


class SectionSerializer(serializers.ModelSerializer):
    adviser_name = serializers.CharField(source="adviser.name", read_only=True, default=None)
    subjects = SectionSubjectSerializer(many=True, read_only=True)

    class Meta:
        model = Section
        fields = ["id", "school_year", "grade_level", "name", "adviser", "adviser_name", "subjects"]


# ---- input ----
class _TeacherField(serializers.IntegerField):
    """A teacher id; it must be a Teacher of the caller's own school."""

    def __init__(self, **kw):
        super().__init__(allow_null=True, **kw)

    def to_internal_value(self, data):
        pk = super().to_internal_value(data)
        teacher = selectors.teachers_of(self.context["school_id"]).filter(pk=pk).first()
        if teacher is None:
            raise serializers.ValidationError("Choose a teacher of this school.")
        return teacher


class YearWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=20)

    def validate_name(self, value):
        match = re.fullmatch(r"([0-9]{4}) *[-–] *([0-9]{4})", value.strip())
        if not match:
            raise serializers.ValidationError("Enter the school year as two years, for example 2026-2027.")
        start, end = int(match[1]), int(match[2])
        if not 2000 <= start <= 2099:
            raise serializers.ValidationError("The first year must be between 2000 and 2099.")
        if end != start + 1:
            raise serializers.ValidationError(f"The second year must be {start + 1}, one year after {start}.")
        value = f"{start}-{end}"
        years, editing = selectors.years_of(self.context["school_id"]), self.context.get("exclude_id")
        # An older year already on file can still be saved under its own name; only a new or renamed one must not be past.
        today = timezone.localdate()
        earliest = today.year - (today.month < 8)  # until July the year that started last year still runs, for a school that joins in the middle of it
        if start < earliest and not years.filter(pk=editing, name=value).exists():
            raise serializers.ValidationError(f"The school year cannot start before {earliest}.")
        clash = years.filter(name__iexact=value).exclude(pk=editing)
        if clash.exists():
            raise serializers.ValidationError("This school year already exists.")
        return value


class SubjectWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)

    def validate_name(self, value):
        value = value.strip()
        clash = selectors.subjects_of(self.context["school_id"]).filter(name__iexact=value).exclude(pk=self.context.get("exclude_id"))
        if clash.exists():
            raise serializers.ValidationError("This subject already exists.")
        return value


class SectionWriteSerializer(serializers.Serializer):
    school_year = serializers.IntegerField()
    grade_level = serializers.ChoiceField(choices=GRADE_LEVELS)
    name = serializers.CharField(max_length=60)
    adviser = _TeacherField(required=False)

    def validate_school_year(self, value):
        return selectors.get_year_or_404(self.context["school_id"], value)

    def validate(self, attrs):
        section = self.context.get("section")
        year = attrs.get("school_year") or (section and section.school_year)
        grade = attrs.get("grade_level", section and section.grade_level)
        name = attrs.get("name", section and section.name)
        clash = year.sections.filter(grade_level=grade, name__iexact=name.strip())
        if section:
            clash = clash.exclude(pk=section.pk)
        if clash.exists():
            raise serializers.ValidationError({"name": "This section already exists for that grade level and school year."})
        adviser = attrs["adviser"] if "adviser" in attrs else (section and section.adviser)
        if adviser and ("adviser" in attrs or "school_year" in attrs):  # one adviser section per teacher in a school year
            has = year.sections.filter(adviser=adviser)
            if section:
                has = has.exclude(pk=section.pk)
            other = has.first()
            if other:
                raise serializers.ValidationError({"adviser": f"{adviser.name} is already the adviser of {other.grade_level} {other.name}. Choose another teacher."})
        return attrs


class SectionStudentsSerializer(serializers.Serializer):
    """Several students to seat in one section. All must be this school's students of the section's grade level."""

    students = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)

    def validate_students(self, value):
        section = self.context["section"]
        found = list(Student.objects.filter(school_id=self.context["school_id"], grade=section.grade_level, pk__in=value))
        if len(found) != len(set(value)):
            raise serializers.ValidationError(f"Choose {section.grade_level} students of this school.")
        return found


class SectionSubjectWriteSerializer(serializers.Serializer):
    section = serializers.IntegerField(required=False)
    subject = serializers.IntegerField(required=False)
    teacher = _TeacherField(required=False)

    def validate_section(self, value):
        return selectors.get_section_or_404(self.context["school_id"], value)

    def validate_subject(self, value):
        return selectors.get_subject_or_404(self.context["school_id"], value)

    def validate(self, attrs):
        if self.context.get("creating"):
            if "section" not in attrs or "subject" not in attrs:
                raise serializers.ValidationError("Choose a section and a subject.")
            if SectionSubject.objects.filter(section=attrs["section"], subject=attrs["subject"]).exists():
                raise serializers.ValidationError({"subject": "This subject is already in the section."})
        return attrs


class SlotSerializer(serializers.ModelSerializer):
    """A period as every dashboard shows it. The teacher and subject come from the section, so a change there shows here."""

    section = serializers.IntegerField(source="section_subject.section_id", read_only=True)
    section_name = serializers.SerializerMethodField()
    subject_name = serializers.CharField(source="section_subject.subject.name", read_only=True)
    teacher = serializers.IntegerField(source="section_subject.teacher_id", read_only=True)
    teacher_name = serializers.CharField(source="section_subject.teacher.name", read_only=True, default=None)
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")

    class Meta:
        model = TimetableSlot
        fields = ["id", "section_subject", "section", "section_name", "subject_name", "teacher", "teacher_name", "day", "start_time", "end_time", "room"]

    @extend_schema_field(serializers.CharField())
    def get_section_name(self, obj):
        s = obj.section_subject.section
        return f"{s.grade_level} {s.name}"


class SlotWriteSerializer(serializers.Serializer):
    section_subject = serializers.IntegerField(required=False)
    day = serializers.IntegerField(min_value=0, max_value=5, required=False)
    days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=5), allow_empty=False, required=False)  # new periods only
    start_time = serializers.TimeField(required=False)
    end_time = serializers.TimeField(required=False)
    room = serializers.CharField(max_length=40, required=False, allow_blank=True)

    def validate_section_subject(self, value):
        return selectors.get_section_subject_or_404(self.context["school_id"], value)

    def validate(self, attrs):
        slot = self.context.get("slot")
        days = attrs.pop("days", None)
        if not slot:
            if "day" in attrs:
                days = days or [attrs.pop("day")]
            if not days or not {"section_subject", "start_time", "end_time"} <= attrs.keys():
                raise serializers.ValidationError("Choose a subject, a day, a start time and an end time.")
            attrs["days"] = sorted(set(days))
        start = attrs.get("start_time", slot and slot.start_time)
        end = attrs.get("end_time", slot and slot.end_time)
        if end <= start:
            raise serializers.ValidationError({"end_time": "The period must end after it starts."})
        return attrs


class GradeWriteSerializer(serializers.Serializer):
    section_subject = serializers.IntegerField()
    student = serializers.IntegerField()
    quarter = serializers.IntegerField(min_value=1, max_value=4)
    score = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100"), allow_null=True)

    def validate(self, attrs):
        link = selectors.teacher_links(self.context["school_id"], self.context["teacher_id"]).filter(pk=attrs["section_subject"]).first()
        if link is None:
            raise serializers.ValidationError({"section_subject": "You do not teach this subject in this section."})
        student = Student.objects.filter(school_id=self.context["school_id"], pk=attrs["student"], section_id=link.section_id).first()
        if student is None:
            raise serializers.ValidationError({"student": "This student is not in that section."})
        return {**attrs, "section_subject": link, "student": student}
