import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from accounts.services import record_event
from cashier import services as cashier_services
from schools.models import School

from .models import SHARED_FIELDS, Application, StudentDetails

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
def submit_application(*, school, data):
    """The school comes from the link, never from what the applicant typed."""
    from .selectors import is_open

    purge_rejected()
    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limit below holds
    if not is_open(school):
        raise RegistrationClosed
    if Application.objects.filter(school=school, status=Application.Status.PENDING).count() >= MAX_PENDING:
        raise TooManyPending
    number = new_transaction_no()
    while Application.objects.filter(school=school, transaction_no=number).exists():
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
    """The locked application becomes one student with their details, and is then removed. The LRN is the student number."""
    a = _lock_pending(actor.school_id, pk)
    if section and section.grade_level != a.grade:
        raise SectionGradeMismatch
    if not a.lrn:  # sent before the LRN was required
        raise LrnMissing
    try:
        with transaction.atomic():
            student = cashier_services.create_student(
                actor=actor, student_no=a.lrn, section=section,
                **{k: getattr(a, k) for k in ("name", "first_name", "middle_name", "last_name", "grade", "contact_number", "guardian_name", "guardian_phone")})
    except IntegrityError:  # student numbers are unique in a school
        raise LrnTaken
    StudentDetails.objects.create(student=student, **{k: getattr(a, k) for k in SHARED_FIELDS})
    a.delete()
    record_event(actor, f"{student.name} was approved as a student of {actor.school.name}", actor.school)
    return student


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
    details, _ = StudentDetails.objects.update_or_create(student=student, defaults=data)
    return details
