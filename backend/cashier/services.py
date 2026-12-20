from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from accounts.services import record_event
from schools.models import School

from .models import Payment, PaymentLine, Student


class AlreadyVoided(Exception):
    pass


@transaction.atomic
def create_student(*, actor, **data):
    return Student.objects.create(school=actor.school, **data)


@transaction.atomic
def create_student_with_login(*, actor, login=None, **data):
    """School admin adds a student. With a log in name the student also gets a Student account (random password, shown once)."""
    from accounts import roles, services as account_services

    student = create_student(actor=actor, **data)
    temporary = None
    if login:
        user, temporary = account_services.create_school_user(actor=actor, name=student.name, email=login, school=actor.school, role=roles.STUDENT)
        student.user = user
        student.save(update_fields=["user"])
    return student, temporary


@transaction.atomic
def link_parent(*, school_id, parent, student_ids):
    """Point these students (of the same school only) at a parent account."""
    Student.objects.filter(school_id=school_id, pk__in=student_ids).update(parent=parent)


@transaction.atomic
def update_student(*, student, data):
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
