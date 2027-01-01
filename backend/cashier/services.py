import re
from decimal import Decimal

from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone

from accounts import roles, selectors as account_selectors
from accounts.models import User
from accounts.services import record_event
from schools.models import School

from . import selectors
from .models import Payment, PaymentLine, Student


class AlreadyVoided(Exception):
    pass


class StudentHasPayments(Exception):
    """A student with receipts cannot be deleted: the receipts must stay on file."""


class LrnActiveElsewhere(Exception):
    """An LRN is Active at one school at a time."""

    MESSAGE = "This LRN is still active at another school. Ask that school to set the student to Inactive first."


def lock_lrns():
    """One change to who holds an LRN at a time, across all schools. Take it before any other lock."""
    Group.objects.select_for_update(no_key=True).get(name=roles.STUDENT)


def student_logins(school, numbers):
    """{student number: the log in name for it}, for students who are about to be active at this school. The name is the number itself.
    Needs lock_lrns, and a check that no other school has these LRNs active."""
    ending = f".demo-{school.pk}" if school.is_demo else ""  # a visitor of a demo never takes the name of a real person
    if not ending:
        _take_back(numbers)
    names = {n: n + ending for n in numbers}
    taken = account_selectors.logins_taken(set(names.values()))
    # Only someone who chose this name themselves, before it was the rule, can still have it.
    return {n: account_selectors.free_login(name) if name in taken else name for n, name in names.items()}


def _take_back(lrns):
    """The log in of a student who left keeps their records but gives the LRN up, so the new school can use it."""
    for user in User.objects.filter(email__in=lrns, student_record__isnull=False).select_related("student_record__details", "school"):
        left = user.student_record.status == Student.Status.INACTIVE
        if user.email in selectors.lrns_of(user.student_record) and (left or user.school.deleted_at or user.school.status == School.Status.SUSPENDED):
            user.email = account_selectors.free_login(f"{user.email}-old")
            if left:
                user.status = User.Status.SUSPENDED
            user.save(update_fields=["email", "status"])


def follow_number(student, old_number):
    """The log in name follows the student number when the LRN is added or corrected, and comes back with a student who returns.
    A name the student chose themselves stays. The password does not change."""
    user, number = student.user, student.student_no
    if user is None or not re.fullmatch(r"[0-9]{12}", number):
        return
    user.refresh_from_db(fields=["email"])
    made_by_us = re.fullmatch(rf"{re.escape(old_number)}(-old)?(-[0-9]+)?(\.demo-[0-9]+)?(-[0-9]+)?", user.email)
    if made_by_us and (number != old_number or made_by_us[1]):
        user.email = student_logins(student.school, [number])[number]
        user.save(update_fields=["email"])


@transaction.atomic
def create_student(*, actor, **data):
    return Student.objects.create(school=actor.school, **data)


@transaction.atomic
def give_login(*, actor, student, username, password="", password_hash=""):
    from accounts import services as account_services

    student.user = account_services.create_school_user(
        actor=actor, name=student.name, email=username, password=password, password_hash=password_hash, school=actor.school, role=roles.STUDENT,
        first_name=student.first_name, middle_name=student.middle_name, last_name=student.last_name)
    student.save(update_fields=["user"])


@transaction.atomic
def update_student_and_login(*, actor, student, data):
    """The school admin or the registrar edits a student. Making the student Inactive also suspends their log in, and Active restores it."""
    from accounts import services as account_services

    before = student.status
    update_student(student=student, data=data)
    if student.status != before and student.user_id:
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
    if "student_no" in data or "status" in data:
        lock_lrns()
    old_number, was_active = student.student_no, student.status == Student.Status.ACTIVE
    if "first_name" not in data and data.get("name", student.name) != student.name:
        data = {**data, "first_name": "", "middle_name": "", "last_name": ""}  # a typed full name makes the parts stale
    # The number is shown as the LRN, so the LRN in the registration details must not keep the old one.
    number, details = data.get("student_no", ""), getattr(student, "details", None)
    if details and number.isdigit() and len(number) == 12 and details.lrn in ("", student.student_no):
        details.lrn = number
        details.save(update_fields=["lrn"])
    for key, value in data.items():
        setattr(student, key, value)
    if student.status == Student.Status.ACTIVE and (student.student_no != old_number or not was_active):
        if selectors.lrns_active_elsewhere(student.school, selectors.lrns_of(student)):
            raise LrnActiveElsewhere
    student.save()
    if "student_no" in data or "status" in data:
        if student.status == Student.Status.ACTIVE or student.student_no != old_number:
            follow_number(student, old_number)
    return student


@transaction.atomic
def release_lrn(*, actor, student):
    """The super admin frees an LRN that a school does not give up: the student becomes Inactive there and their log in stops."""
    lock_lrns()
    student.status = Student.Status.INACTIVE
    student.save(update_fields=["status"])
    if student.user_id:
        User.objects.filter(pk=student.user_id).update(status=User.Status.SUSPENDED)
    record_event(actor, f"{student.name} was made Inactive at {student.school.name}, so another school can use their LRN", student.school)


@transaction.atomic
def post_payment(*, actor, student, items, method, note="", reference=""):
    """One receipt for one or more items. Takes the next receipt number under a row lock, so two cashiers never get the same one."""
    school = School.objects.select_for_update().get(pk=actor.school_id)
    school.last_receipt_no += 1
    school.save(update_fields=["last_receipt_no"])
    payment = Payment.objects.create(
        school=school, student=student, receipt_no=school.last_receipt_no,
        amount=sum(Decimal(str(i["amount"])) for i in items), method=method, note=note,
        reference="" if method == Payment.Method.CASH else reference, received_by=actor,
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
