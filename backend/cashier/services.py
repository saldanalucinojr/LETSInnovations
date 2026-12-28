from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from accounts.services import record_event
from schools.models import School

from .models import Payment, PaymentLine, Student


class AlreadyVoided(Exception):
    pass


class StudentHasPayments(Exception):
    """A student with receipts cannot be deleted: the receipts must stay on file."""


@transaction.atomic
def create_student(*, actor, **data):
    return Student.objects.create(school=actor.school, **data)


@transaction.atomic
def give_login(*, actor, student):
    """The student number becomes the log in name. Returns the temporary password, which is visible only now."""
    from accounts import roles, selectors as account_selectors, services as account_services

    login, n = student.student_no, 2
    while account_selectors.email_taken(login):  # log in names are shared by all schools, so a transferee's LRN may be in use
        login, n = f"{student.student_no}-{n}", n + 1
    student.user, temporary = account_services.create_school_user(
        actor=actor, name=student.name, email=login, school=actor.school, role=roles.STUDENT,
        first_name=student.first_name, middle_name=student.middle_name, last_name=student.last_name)
    student.save(update_fields=["user"])
    return temporary


@transaction.atomic
def update_student_as_admin(*, actor, student, data):
    """School admin edits a student. Making the student Inactive also suspends their log in, and Active restores it."""
    from accounts import services as account_services
    from accounts.models import User

    update_student(student=student, data=data)
    if "status" in data and student.user_id:
        account_services.update_user_in_own_school(
            actor=actor, user=student.user,
            data={"status": User.Status.SUSPENDED if student.status == Student.Status.INACTIVE else User.Status.ACTIVE})
    return student


@transaction.atomic
def delete_student(*, actor, student):
    """Remove a student and their log in. Refused when receipts exist: set the student Inactive instead."""
    from accounts import services as account_services

    if student.payments.exists():
        raise StudentHasPayments
    user, name = student.user, student.name
    student.delete()
    if user:
        account_services.delete_school_user(actor=actor, user=user)
    record_event(actor, f"Student {name} was removed from {actor.school.name}", actor.school)


@transaction.atomic
def change_grade_level(*, actor, student, grade):
    """Registrar moves a returning student to another grade level, and nothing else changes.
    A section belongs to one grade level, so a section of the old grade is cleared: the student waits for a section of the new one."""
    from enrollment.models import StudentDetails

    old = student.grade
    student.grade = grade
    cleared = bool(student.section_id and student.section.grade_level != grade)
    if cleared:
        student.section = None
    student.save(update_fields=["grade", "section"])
    if old and old != grade:
        StudentDetails.objects.update_or_create(student=student, defaults={"kind": StudentDetails.Kind.OLD})
    record_event(actor, f"{student.name} moved from {old or 'no grade'} to {grade} at {actor.school.name}", actor.school)
    return student, cleared


@transaction.atomic
def link_parent(*, school_id, parent, student_ids):
    """Point these students (of the same school only) at a parent account."""
    Student.objects.filter(school_id=school_id, pk__in=student_ids).update(parent=parent)


@transaction.atomic
def update_student(*, student, data):
    if "first_name" not in data and data.get("name", student.name) != student.name:
        data = {**data, "first_name": "", "middle_name": "", "last_name": ""}  # a typed full name makes the parts stale
    # The number is shown as the LRN, so the LRN in the registration details must not keep the old one.
    number, details = data.get("student_no", ""), getattr(student, "details", None)
    if details and number.isdigit() and len(number) == 12 and details.lrn in ("", student.student_no):
        details.lrn = number
        details.save(update_fields=["lrn"])
    for key, value in data.items():
        setattr(student, key, value)
    student.save()
    return student


@transaction.atomic
def post_payment(*, actor, student, items, method, note=""):
    """One receipt for one or more items. Takes the next receipt number under a row lock, so two cashiers never get the same one."""
    school = School.objects.select_for_update().get(pk=actor.school_id)
    school.last_receipt_no += 1
    school.save(update_fields=["last_receipt_no"])
    payment = Payment.objects.create(
        school=school, student=student, receipt_no=school.last_receipt_no,
        amount=sum(Decimal(str(i["amount"])) for i in items), method=method, note=note, received_by=actor,
    )
    PaymentLine.objects.bulk_create(
        [PaymentLine(payment=payment, category=i["category"], description=i.get("description", ""), amount=i["amount"]) for i in items]
    )
    return payment


@transaction.atomic
def void_payment(*, actor, payment, reason):
    payment = Payment.objects.select_for_update().select_related("student", "school").get(pk=payment.pk)
    if payment.status == Payment.Status.VOIDED:
        raise AlreadyVoided
    payment.status = Payment.Status.VOIDED
    payment.voided_by = actor
    payment.voided_at = timezone.now()
    payment.void_reason = reason
    payment.save(update_fields=["status", "voided_by", "voided_at", "void_reason"])
    record_event(actor, f"Receipt {payment.receipt} for {payment.student.name} was voided: {reason}", payment.school)
    return payment
