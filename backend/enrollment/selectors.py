import re

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts import roles
from cashier.selectors import student_no_taken  # noqa: F401  (used by the serializers)
from cashier.models import Student
from schools.models import School

from .models import Application, StudentDetails

# Except for the public form, every function takes the school id (or the signed-in user) and filters by it.


def school_by_slug_or_404(slug):
    return get_object_or_404(School, slug=slug)


def is_open(school):
    return school.registration_open and school.status == School.Status.ACTIVE


def applications_of(school_id):
    return Application.objects.filter(school_id=school_id).select_related("decided_by")


def get_application_or_404(school_id, pk):
    """Another school's application is a 404, the same as one that does not exist."""
    return get_object_or_404(applications_of(school_id), pk=pk)


def suggest_student_no(school_id):
    """The number after the highest "<year>-<digits>" of this school, written with as many digits."""
    prefix = f"{timezone.localdate().year}-"
    used = [n[len(prefix):] for n in Student.objects.filter(school_id=school_id, student_no__startswith=prefix).values_list("student_no", flat=True)
            if re.fullmatch(r"[0-9]+", n[len(prefix):])]
    top = max(used, key=int, default="0000")
    return f"{prefix}{int(top) + 1:0{len(top)}d}"


def duplicates_of(application):
    """Students and other pending applications of the same school that look like the same person."""
    sid, first, last, born = application.school_id, application.first_name, application.last_name, application.birth_date
    named = Q(first_name__iexact=first, last_name__iexact=last)
    # Students added by hand may have no birth date, and older ones only a full name, so for them the name alone is a match.
    old_name = Q(first_name="", last_name="") & (Q(name__iexact=f"{last}, {first}") | Q(name__istartswith=f"{last}, {first} "))
    match = (named | old_name) & (Q(details__birth_date=born) | Q(details__birth_date=None))
    other_match = named & Q(birth_date=born)
    if application.lrn:
        match |= Q(details__lrn=application.lrn)
        other_match |= Q(lrn=application.lrn)
    students = Student.objects.filter(match, school_id=sid)
    others = applications_of(sid).filter(other_match, status=Application.Status.PENDING).exclude(pk=application.pk)
    return [f"{s.name} is already a student, no. {s.student_no}." for s in students] + [f"{a.name} has another pending application." for a in others]


def visible_student_or_404(user, pk):
    """A student this user can already see in their own dashboard."""
    role = user.groups.values_list("name", flat=True).first()
    students = Student.objects.filter(school_id=user.school_id)
    if role == roles.TEACHER:
        from academics.selectors import teacher_scope

        advising, teaching = teacher_scope(user.school_id, user.pk)
        students = students.filter(section_id__in=advising | teaching.keys())
    elif role == roles.STUDENT:
        students = students.filter(user_id=user.pk)
    elif role == roles.PARENT:
        students = students.filter(parent_id=user.pk)
    elif role not in (roles.SCHOOL_ADMIN, roles.REGISTRAR, roles.CASHIER):
        students = students.none()
    return get_object_or_404(students, pk=pk)


def details_of(student):
    """The saved details, or blank ones for a student who was added by hand."""
    return StudentDetails.objects.filter(student=student).first() or StudentDetails(student=student)
