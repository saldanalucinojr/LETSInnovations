from django.http import Http404

from accounts.models import User
from accounts.roles import TEACHER

from .models import Grade, Section, SectionSubject, SchoolYear, Subject, TimetableSlot


def years_of(school_id):
    return SchoolYear.objects.filter(school_id=school_id)


def sections_of(school_id):
    return (Section.objects.filter(school_id=school_id).select_related("adviser")
            .prefetch_related("subjects__subject", "subjects__teacher"))


def subjects_of(school_id):
    return Subject.objects.filter(school_id=school_id)


def teachers_of(school_id):
    return User.objects.filter(school_id=school_id, groups__name=TEACHER)


def _get(qs, pk):
    try:
        return qs.get(pk=pk)
    except qs.model.DoesNotExist:
        raise Http404


def get_year_or_404(school_id, pk):
    return _get(years_of(school_id), pk)


def get_section_or_404(school_id, pk):
    return _get(Section.objects.filter(school_id=school_id), pk)


def get_subject_or_404(school_id, pk):
    return _get(subjects_of(school_id), pk)


def get_section_subject_or_404(school_id, pk):
    return _get(SectionSubject.objects.filter(school_id=school_id).select_related("section", "subject", "teacher"), pk)


def slots_of(school_id):
    return TimetableSlot.objects.filter(school_id=school_id).select_related(
        "section_subject__subject", "section_subject__teacher", "section_subject__section")


def teacher_slots(school_id, teacher_id):
    return slots_of(school_id).filter(section_subject__teacher_id=teacher_id)


def section_slots(school_id, section_id):
    return slots_of(school_id).filter(section_subject__section_id=section_id)


def get_slot_or_404(school_id, pk):
    return _get(slots_of(school_id), pk)


def teacher_scope(school_id, teacher_id):
    """Where a teacher works: the sections they advise, and the subjects they teach in each section."""
    advising = set(Section.objects.filter(school_id=school_id, adviser_id=teacher_id).values_list("id", flat=True))
    teaching = {}
    for link in SectionSubject.objects.filter(school_id=school_id, teacher_id=teacher_id).select_related("subject"):
        teaching.setdefault(link.section_id, []).append(link.subject.name)
    return advising, teaching


def teacher_links(school_id, teacher_id):
    return SectionSubject.objects.filter(school_id=school_id, teacher_id=teacher_id).select_related("section__school_year", "subject")


def grades_of(link):
    return Grade.objects.filter(section_subject=link)
