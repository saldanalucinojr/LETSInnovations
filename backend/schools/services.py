from django.db import transaction

from accounts import services as account_services

from .models import School


@transaction.atomic
def create_school(*, actor, name, plan, email, phone=""):
    """Only the school. Its school admin is added afterwards by the super admin."""
    school = School.objects.create(name=name, plan=plan, email=email.strip().lower(), phone=phone)
    account_services.record_event(actor, f"{school.name} was added on the {plan} plan", school)
    return school


@transaction.atomic
def set_school_plan(*, actor, school, plan):
    if school.plan != plan:
        old, school.plan = school.plan, plan
        school.save(update_fields=["plan"])
        account_services.record_event(actor, f"{school.name} moved from the {old} plan to the {plan} plan", school)
    return school


@transaction.atomic
def set_school_status(*, actor, school, status):
    if school.status != status:
        school.status = status
        school.save(update_fields=["status"])
        verb = "suspended" if status == School.Status.SUSPENDED else "reactivated"
        account_services.record_event(actor, f"{school.name} was {verb}", school)
    return school
