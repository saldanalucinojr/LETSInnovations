from django.db.models import Q
from django.shortcuts import get_object_or_404

from academics.selectors import years_of
from accounts import roles
from cashier.models import GRADE_LEVELS, Student
from schools.models import School

from .models import SHARED_FIELDS, Application, StudentDetails

LRN_DIGITS = 12
MAX_GRADES_UP = 2  # the next grade level, or one more for an accelerated student
CORE_FIELDS = ("name", "first_name", "middle_name", "last_name", "contact_number", "guardian_name", "guardian_phone")  # kept on the student record
SCHOOL_KEEPS = ("lrn", "birth_date", "sex")  # once on record, an old student cannot change these in the form

# Except for the public form, every function takes the school id (or the signed-in user) and filters by it.


def school_by_slug_or_404(slug):
    return get_object_or_404(School, slug=slug, product=School.Product.SIS)


def is_open(school):
    return school.registration_open and school.status == School.Status.ACTIVE and not school.trial_over


def applications_of(school_id):
    return Application.objects.filter(school_id=school_id).select_related("decided_by", "student")


def pending_summary(school_id, limit=5):
    """What the notification bell shows: how many applications wait, and the newest few, with only what it prints."""
    pending = Application.objects.filter(school_id=school_id, status=Application.Status.PENDING)
    return {"count": pending.count(), "latest": list(pending.order_by("-created_at", "-id").values("id", "name", "grade", "transaction_no", "created_at")[:limit])}


def get_application_or_404(school_id, pk):
    """Another school's application is a 404, the same as one that does not exist."""
    return get_object_or_404(applications_of(school_id), pk=pk)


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
    students = Student.objects.filter(match, school_id=sid).exclude(pk=application.student_id)  # an old student is not their own duplicate
    others = applications_of(sid).filter(other_match, status=Application.Status.PENDING).exclude(pk=application.pk)
    return [f"{s.name} is already a student, no. {s.student_no}." for s in students] + [f"{a.name} has another pending application." for a in others]


def grades_open_to(grade):
    """The grade levels an old student may register for: above the current one, by at most two."""
    if grade not in GRADE_LEVELS:
        return []
    at = GRADE_LEVELS.index(grade) + 1
    return GRADE_LEVELS[at:at + MAX_GRADES_UP]


def returning_record(student):
    """What the school has on file for an old student, under the names the registration form uses."""
    details = details_of(student)
    record = {**{k: getattr(details, k) for k in SHARED_FIELDS}, **{k: getattr(student, k) for k in CORE_FIELDS}}
    if not record["lrn"] and student.student_no.isdigit() and len(student.student_no) == LRN_DIGITS:
        record["lrn"] = student.student_no
    return record


def enrollment_year(school):
    """What the school admin chose, or else the current school year."""
    return school.enrollment_year or years_of(school.pk).filter(is_current=True).values_list("name", flat=True).first() or ""


def approval_of(student):
    """The latest approved registration of a student, or None."""
    return StudentDetails.objects.filter(student=student, enrolled_at__isnull=False).first()


def enrolled_for(student, year):
    """An approved student sends no other registration for the same school year."""
    approval = approval_of(student)
    return bool(approval) and approval.enrolled_year == year


def last_application_of(student):
    return applications_of(student.school_id).filter(student=student).order_by("-id").first()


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
