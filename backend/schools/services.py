from django.db import transaction

from accounts import services as account_services
from accounts.roles import SCHOOL_ADMIN

from .models import School


@transaction.atomic
def create_school(*, actor, name, plan, admin_email):
    school = School.objects.create(name=name, plan=plan)
    account_services.create_school_user(
        actor=None, name=admin_email.split("@")[0], email=admin_email, school=school, role=SCHOOL_ADMIN
    )
    account_services.record_event(actor, f"{school.name} was added on the {plan} plan", school)
    return school


@transaction.atomic
def set_school_status(*, actor, school, status):
    if school.status != status:
        school.status = status
        school.save(update_fields=["status"])
        verb = "suspended" if status == School.Status.SUSPENDED else "reactivated"
        account_services.record_event(actor, f"{school.name} was {verb}", school)
    return school
