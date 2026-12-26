from django.db import transaction

from accounts import roles, services as account_services

from .models import School


@transaction.atomic
def create_school(*, actor, name, plan, email, phone=""):
    """Only the school. Its school admin is added afterwards by the super admin."""
    school = School.objects.create(name=name, plan=plan, email=email.strip().lower(), phone=phone)
    account_services.record_event(actor, f"{school.name} was added on the {plan} plan", school)
    return school


@transaction.atomic
def create_school_with_admin(*, actor, admin=None, **school_data):
    """The super admin's Add school. With `admin` details the school admin is made too, with the password typed in,
    which they replace at their first log in."""
    school = create_school(actor=actor, **school_data)
    if admin:
        account_services.create_school_user(actor=actor, school=school, role=roles.SCHOOL_ADMIN, **admin)
    return school


@transaction.atomic
def set_school_plan(*, actor, school, plan):
    if school.plan != plan:
        old, school.plan = school.plan, plan
        school.save(update_fields=["plan"])
        account_services.record_event(actor, f"{school.name} moved from the {old} plan to the {plan} plan", school)
    return school


@transaction.atomic
def set_registration_open(*, actor, school, is_open):
    if school.registration_open != is_open:
        school.registration_open = is_open
        school.save(update_fields=["registration_open"])
        account_services.record_event(actor, f"Online registration was {'opened' if is_open else 'closed'} at {school.name}", school)
    return school


@transaction.atomic
def set_school_status(*, actor, school, status):
    if school.status != status:
        school.status = status
        school.save(update_fields=["status"])
        verb = "suspended" if status == School.Status.SUSPENDED else "reactivated"
        account_services.record_event(actor, f"{school.name} was {verb}", school)
    return school
