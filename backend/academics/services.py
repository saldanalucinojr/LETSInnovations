from django.db import transaction

from accounts.services import record_event

from .models import Grade, Section, SectionSubject, SchoolYear, Subject, TimetableSlot


class InUse(Exception):
    """Something still depends on this record."""


class Conflict(Exception):
    """A period would put a section or a teacher in two places at once."""


def _make_only_current(year):
    SchoolYear.objects.filter(school_id=year.school_id).exclude(pk=year.pk).update(is_current=False)
    year.is_current = True
    year.save(update_fields=["is_current"])


@transaction.atomic
def create_year(*, actor, name, is_current=False):
    first = not SchoolYear.objects.filter(school=actor.school).exists()
    year = SchoolYear.objects.create(school=actor.school, name=name)
    if is_current or first:  # the first year is the current one
        _make_only_current(year)
    record_event(actor, f"School year {name} was added at {actor.school.name}", actor.school)
    return year


@transaction.atomic
def update_year(*, actor, year, data):
    if "name" in data:
        year.name = data["name"]
        year.save(update_fields=["name"])
    if data.get("is_current"):
        _make_only_current(year)
    return year


@transaction.atomic
def delete_year(*, actor, year):
    if year.sections.exists():
        raise InUse("This school year has sections. Remove them first.")
    year.delete()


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
