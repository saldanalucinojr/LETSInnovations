import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from accounts.services import record_event
from cashier import services as cashier_services
from cashier.models import Student
from schools.models import School

from .models import NO_LRN_GRADES, SHARED_FIELDS, Application, StudentDetails

MAX_PENDING = 500  # per school, so a flood of false applications stops somewhere
KEEP_REJECTED = timedelta(days=7)


class RegistrationClosed(Exception):
    pass


class TooManyPending(Exception):
    pass


class AlreadyRejected(Exception):
    pass


class LrnMissing(Exception):
    pass


class LrnTaken(Exception):
    pass


class SectionGradeMismatch(Exception):
    pass


def purge_rejected():
    """shortcut: runs when applications are listed or sent, use a scheduled job when the project has one."""
    Application.objects.filter(status=Application.Status.REJECTED, decided_at__lt=timezone.now() - KEEP_REJECTED).delete()


def new_transaction_no():
    """Six random digits: easy to read out, and it does not show how many registrations a school has."""
    return str(100000 + secrets.randbelow(900000))


@transaction.atomic
def submit_application(*, school, data, walk_in=False):
    """The school comes from the link, or from the signed-in staff for a walk-in, never from what the applicant typed.
    Staff can take a walk-in while online registration is closed or full."""
    from .selectors import is_open

    purge_rejected()
    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limit below holds
    if not walk_in and not is_open(school):
        raise RegistrationClosed
    if not walk_in and Application.objects.filter(school=school, status=Application.Status.PENDING).count() >= MAX_PENDING:
        raise TooManyPending
    number = new_transaction_no()
    # A pupil without an LRN keeps this as their student number, so it must differ from those too.
    while Application.objects.filter(school=school, transaction_no=number).exists() or Student.objects.filter(school=school, student_no=number).exists():
        number = new_transaction_no()
    return Application.objects.create(school=school, transaction_no=number, consent_at=timezone.now(), **data)


def _lock_pending(school_id, pk):
    application = Application.objects.select_for_update().filter(school_id=school_id, pk=pk).first()
    if application is None:
        raise Http404
    if application.status != Application.Status.PENDING:
        raise AlreadyRejected
    return application


@transaction.atomic
def update_application(*, actor, pk, data):
    application = _lock_pending(actor.school_id, pk)
    for key, value in data.items():
        setattr(application, key, value)
    application.save(update_fields=list(data) or None)
    return application


@transaction.atomic
def approve_application(*, actor, pk, section=None):
    """The locked application becomes one student with their details and a log in, and is then removed.
    The LRN is the student number; a kindergarten pupil without one uses the transaction number until staff enter it.
    Returns (student, temporary_password)."""
    a = _lock_pending(actor.school_id, pk)
    if section and section.grade_level != a.grade:
        raise SectionGradeMismatch
    if not a.lrn and a.grade not in NO_LRN_GRADES:  # sent before the LRN was required
        raise LrnMissing
    try:
        with transaction.atomic():
            student = cashier_services.create_student(
                actor=actor, student_no=a.lrn or a.transaction_no, section=section,
                **{k: getattr(a, k) for k in ("name", "first_name", "middle_name", "last_name", "grade", "contact_number", "guardian_name", "guardian_phone")})
    except IntegrityError:  # student numbers are unique in a school
        raise LrnTaken
    StudentDetails.objects.create(student=student, **{k: getattr(a, k) for k in SHARED_FIELDS})
    a.delete()
    record_event(actor, f"{student.name} was approved as a student of {actor.school.name}", actor.school)
    return student, cashier_services.give_login(actor=actor, student=student)


@transaction.atomic
def reject_application(*, actor, pk, reason):
    a = _lock_pending(actor.school_id, pk)
    a.status, a.reason, a.decided_by, a.decided_at = Application.Status.REJECTED, reason, actor, timezone.now()
    a.save(update_fields=["status", "reason", "decided_by", "decided_at"])
    # No name here: the log outlives the application, which is deleted after a week.
    record_event(actor, f"A student registration was rejected at {actor.school.name}", actor.school)
    return a


@transaction.atomic
def save_details(*, student, data):
    """For a student who came through registration, the student number follows the LRN when it is added or corrected.
    The log in name stays, so the student can still sign in. Students added by hand keep the number the school gave them."""
    old, lrn = StudentDetails.objects.filter(student=student).first(), data.get("lrn")
    if lrn and old and old.consent_at and old.lrn in ("", student.student_no) and lrn != student.student_no:
        student.student_no = lrn
        try:
            with transaction.atomic():
                student.save(update_fields=["student_no"])
        except IntegrityError:
            raise LrnTaken
    details, _ = StudentDetails.objects.update_or_create(student=student, defaults=data)
    return details
