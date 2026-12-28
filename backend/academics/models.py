from django.conf import settings
from django.db import models
from django.db.models import F, Q

from schools.models import School


class SchoolYear(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="school_years")
    name = models.CharField(max_length=20)  # for example 2026-2027
    is_current = models.BooleanField(default=False)
    is_closed = models.BooleanField(default=False, db_default=False)  # closing the current year is what allows the next one
    closed_at = models.DateTimeField(null=True, blank=True)  # students on record before this count as old students

    class Meta:
        ordering = ["-name"]
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="unique_year_name_per_school"),
            models.UniqueConstraint(fields=["school"], condition=Q(is_current=True), name="one_current_year_per_school"),
        ]

    def __str__(self):
        return self.name


class Section(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="sections")
    school_year = models.ForeignKey(SchoolYear, on_delete=models.PROTECT, related_name="sections")
    grade_level = models.CharField(max_length=20)
    name = models.CharField(max_length=60)
    adviser = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["grade_level", "name"]
        constraints = [models.UniqueConstraint(fields=["school_year", "grade_level", "name"], name="unique_section_per_year")]


class Subject(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="subjects")
    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="unique_subject_per_school")]


class SectionSubject(models.Model):
    """A subject taught in a section, with the teacher who teaches it there."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="subjects")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="section_links")
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["subject__name"]
        constraints = [models.UniqueConstraint(fields=["section", "subject"], name="unique_subject_per_section")]


class TimetableSlot(models.Model):
    """One period of the master timetable: a subject of a section (and so its teacher) on a day and time."""

    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    section_subject = models.ForeignKey(SectionSubject, on_delete=models.CASCADE, related_name="slots")
    day = models.PositiveSmallIntegerField()  # 0 = Monday ... 5 = Saturday
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["day", "start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(day__lte=5), name="slot_day_mon_to_sat"),
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="slot_ends_after_start"),
        ]


class Grade(models.Model):
    """A student's score for one subject in one quarter. Only the subject's teacher in that section writes it."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    student = models.ForeignKey("cashier.Student", on_delete=models.CASCADE, related_name="grades")
    section_subject = models.ForeignKey(SectionSubject, on_delete=models.CASCADE, related_name="grades")
    quarter = models.PositiveSmallIntegerField()  # 1 to 4
    score = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "section_subject", "quarter"], name="one_grade_per_quarter"),
            models.CheckConstraint(condition=Q(quarter__gte=1, quarter__lte=4), name="grade_quarter_1_to_4"),
            models.CheckConstraint(condition=Q(score__gte=0, score__lte=100), name="grade_score_0_to_100"),
        ]
