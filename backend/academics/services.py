from django.db import transaction
from django.utils import timezone

from accounts.models import User
from accounts.services import record_event
from cashier.models import Student

from . import selectors
from .models import Grade, Section, SectionSubject, SchoolYear, Subject, TimetableSlot


class InUse(Exception):
    """Something still depends on this record."""


class Conflict(Exception):
    """A period would put a section or a teacher in two places at once."""


def _make_only_current(year):
    SchoolYear.objects.filter(school_id=year.school_id).exclude(pk=year.pk).update(is_current=False)
    year.is_current = True
    year.save(update_fields=["is_current"])


def _current_year(school_id):
    return SchoolYear.objects.select_for_update().filter(school_id=school_id, is_current=True).first()


@transaction.atomic
def create_year(*, actor, name):
    """A new year becomes the current one. The one before it has to be closed first."""
    current = _current_year(actor.school_id)
    if current and not current.is_closed:
        raise InUse(f"Close SY {current.name} before adding the next school year.")
    if current and name <= current.name:
        raise InUse(f"Choose a school year after {current.name}.")
    year = SchoolYear.objects.create(school=actor.school, name=name)
    _make_only_current(year)
    record_event(actor, f"School year {name} was added at {actor.school.name}", actor.school)
    return year


@transaction.atomic
def update_year(*, actor, year, data):
    if "name" in data:
        year.name = data["name"]
        year.save(update_fields=["name"])
    return year


@transaction.atomic
def close_year(*, actor, year):
    """Closing locks nothing. A later year that was added before closing existed becomes current right away."""
    current = _current_year(year.school_id)
    if not current or current.pk != year.pk:
        raise InUse("Only the current school year can be closed.")
    current.is_closed, current.closed_at = True, timezone.now()
    current.save(update_fields=["is_closed", "closed_at"])
    record_event(actor, f"School year {current.name} was closed at {actor.school.name}", actor.school)
    later = SchoolYear.objects.filter(school_id=year.school_id, name__gt=current.name).order_by("name").first()
    if later:
        _make_only_current(later)
    return current


@transaction.atomic
def reopen_year(*, actor, year):
    """Undo a close, possible until the next year is added."""
    current = _current_year(year.school_id)
    if not current or current.pk != year.pk or not current.is_closed:
        raise InUse("This school year can no longer be reopened.")
    current.is_closed, current.closed_at = False, None
    current.save(update_fields=["is_closed", "closed_at"])
    record_event(actor, f"School year {current.name} was reopened at {actor.school.name}", actor.school)
    return current


@transaction.atomic
def copy_year(*, actor, year):
    """Bring the sections of the previous school year into this one, with their advisers, subjects and subject teachers.
    Sections this year already has are left alone. Timetable periods, students and grades are not copied.
    A suspended teacher is left out. Returns (the year copied from, sections added, subjects added)."""
    SchoolYear.objects.select_for_update().get(pk=year.pk)  # a double click copies once
    source = selectors.previous_year_with_sections(year.school_id, year)
    if source is None:
        raise InUse("There is no earlier school year with sections to copy.")
    teachers = set(selectors.teachers_of(year.school_id).exclude(status=User.Status.SUSPENDED).values_list("pk", flat=True))
    mine = Section.objects.filter(school_id=year.school_id, school_year=year)
    have = set(mine.values_list("grade_level", "name"))
    advising = set(mine.values_list("adviser_id", flat=True))
    sections = subjects = 0
    for old in selectors.sections_of(year.school_id).filter(school_year=source):
        if (old.grade_level, old.name) in have:
            continue
        adviser = old.adviser_id if old.adviser_id in teachers - advising else None
        new = Section.objects.create(school=actor.school, school_year=year, grade_level=old.grade_level, name=old.name, adviser_id=adviser)
        links = SectionSubject.objects.bulk_create(
            SectionSubject(school=actor.school, section=new, subject_id=link.subject_id,
                           teacher_id=link.teacher_id if link.teacher_id in teachers else None)
            for link in old.subjects.all())
        sections, subjects = sections + 1, subjects + len(links)
    if not sections:
        raise InUse(f"This school year already has every section of {source.name}.")
    record_event(actor, f"{sections} sections were copied from {source.name} to {year.name} at {actor.school.name}", actor.school)
    return source, sections, subjects


@transaction.atomic
def delete_year(*, actor, year):
    if year.sections.exists():
        raise InUse("This school year has sections. Remove them first.")
    was_current = year.is_current
    year.delete()
    previous = SchoolYear.objects.filter(school_id=actor.school_id).order_by("-name").first()
    if was_current and previous:  # removing a year added by mistake puts the one before it back
        _make_only_current(previous)


@transaction.atomic
def create_section(*, actor, **data):
    section = Section.objects.create(school=actor.school, **data)
    record_event(actor, f"Section {section.grade_level} {section.name} was added at {actor.school.name}", actor.school)
    return section


@transaction.atomic
def update_section(*, actor, section, data):
    for key, value in data.items():
        setattr(section, key, value)
    section.save()
    return section


def _guard_grades(grades, what):
    if grades.exists():  # deleting would erase the teachers' recorded grades with it
        raise InUse(f"{what} has recorded grades, so it cannot be removed. Grades must stay on file.")


@transaction.atomic
def delete_section(*, actor, section):
    _guard_grades(Grade.objects.filter(section_subject__section=section), "This section")
    section.delete()  # its subject assignments go with it


@transaction.atomic
def create_subject(*, actor, name):
    return Subject.objects.create(school=actor.school, name=name)


@transaction.atomic
def update_subject(*, actor, subject, data):
    subject.name = data["name"]
    subject.save(update_fields=["name"])
    return subject


@transaction.atomic
def delete_subject(*, actor, subject):
    _guard_grades(Grade.objects.filter(section_subject__subject=subject), "This subject")
    subject.delete()  # also leaves every section it was in


@transaction.atomic
def add_section_subject(*, actor, section, subject, teacher=None):
    return SectionSubject.objects.create(school=actor.school, section=section, subject=subject, teacher=teacher)


@transaction.atomic
def update_section_subject(*, actor, link, data):
    if "teacher" in data:
        link.teacher = data["teacher"]
        for slot in link.slots.all():  # the new teacher must be free for every period this subject already has
            _check_free(link, slot.day, slot.start_time, slot.end_time, exclude=slot)
        link.save(update_fields=["teacher"])
    return link


@transaction.atomic
def remove_section_subject(*, actor, link):
    _guard_grades(link.grades.all(), "This subject in this section")
    link.delete()


def _check_free(link, day, start, end, exclude=None):
    """The section has one class at a time, and a teacher is in one room at a time."""
    base = TimetableSlot.objects.filter(school_id=link.school_id, day=day, start_time__lt=end, end_time__gt=start)
    if exclude:
        base = base.exclude(pk=exclude.pk)
    if base.filter(section_subject__section_id=link.section_id).exists():
        raise Conflict("This section already has a class at that time.")
    if link.teacher_id and base.filter(section_subject__teacher_id=link.teacher_id).exists():
        raise Conflict(f"{link.teacher.name} already teaches another section at that time.")


@transaction.atomic
def create_slots(*, actor, section_subject, days, start_time, end_time, room=""):
    """The same period on each of the days. All are added, or, if any day is taken, none."""
    slots = []
    for day in days:
        try:
            _check_free(section_subject, day, start_time, end_time)
        except Conflict as e:
            raise Conflict(f"{TimetableSlot.DAYS[day]}: {e}")
        slots.append(TimetableSlot.objects.create(school=actor.school, section_subject=section_subject, day=day, start_time=start_time, end_time=end_time, room=room))
    return slots


@transaction.atomic
def update_slot(*, actor, slot, data):
    link = data.get("section_subject", slot.section_subject)
    day, start, end = data.get("day", slot.day), data.get("start_time", slot.start_time), data.get("end_time", slot.end_time)
    _check_free(link, day, start, end, exclude=slot)
    for key, value in data.items():
        setattr(slot, key, value)
    slot.save()
    return slot


@transaction.atomic
def delete_slot(*, actor, slot):
    slot.delete()


@transaction.atomic
def set_grade(*, actor, link, student, quarter, score):
    """The subject teacher records (or, with no score, clears) one quarter's grade."""
    if score is None:
        Grade.objects.filter(student=student, section_subject=link, quarter=quarter).delete()
        return None
    grade, _ = Grade.objects.update_or_create(student=student, section_subject=link, quarter=quarter,
                                              defaults={"score": score, "school_id": link.school_id})
    return grade


def add_students(*, actor, section, students):
    """Seat students in a section; one already in another section moves. Returns how many changed."""
    added = Student.objects.filter(pk__in=[s.pk for s in students]).exclude(section=section).update(section=section)
    record_event(actor, f"{added} students were added to {section.grade_level} {section.name} at {actor.school.name}", actor.school)
    return added
