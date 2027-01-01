from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts import roles, services as account_services

from .models import PlanPrice, School, SchoolLogo


@transaction.atomic
def create_school(*, actor, name, plan, email, phone="", tin="", address="", barangay="", city="", province="", product=School.Product.SIS):
    """Only the school. Its school admin is added afterwards by the super admin."""
    school = School.objects.create(product=product, name=name, plan=plan, email=email.strip().lower(), phone=phone, tin=tin, address=address, barangay=barangay, city=city, province=province)
    if school.limited:
        _start_trial(school)
    account_services.record_event(actor, f"{school.name} was added on the {plan} plan", school)
    return school


@transaction.atomic
def create_school_with_admin(*, actor, admin=None, **school_data):
    """The super admin's Add school. With `admin` details the school admin is made too, with the password typed in."""
    school = create_school(actor=actor, **school_data)
    if admin:
        account_services.create_school_user(actor=actor, school=school, role=roles.SCHOOL_ADMIN, **admin)
    return school


@transaction.atomic
def set_school_plan(*, actor, school, plan):
    if school.plan != plan:
        old, school.plan = school.plan, plan
        school.upgrade_requested_at = None  # answered
        school.save(update_fields=["plan", "upgrade_requested_at"])
        if school.limited:
            _start_trial(school)
        account_services.record_event(actor, f"{school.name} moved from the {old} plan to the {plan} plan", school)
    return school


@transaction.atomic
def update_plan_price(*, actor, plan_price, data):
    changed = [field for field, value in data.items() if getattr(plan_price, field) != value]
    if changed:
        for field in changed:
            setattr(plan_price, field, data[field])
        plan_price.save(update_fields=changed)
        if data.get("recommended"):  # one per product
            PlanPrice.objects.filter(product=plan_price.product).exclude(pk=plan_price.pk).update(recommended=False)
        account_services.record_event(actor, f"{plan_price.get_product_display()}: the {plan_price.title} plan changed ({', '.join(changed)})")
    return plan_price


def _start_trial(school):
    school.trial_ends_on = timezone.localdate() + timedelta(days=School.TRIAL_DAYS)
    school.save(update_fields=["trial_ends_on"])


@transaction.atomic
def request_upgrade(*, actor, school):
    """Asking twice is the same request. The super admin takes the payment and changes the plan."""
    if school.limited and not school.upgrade_requested_at:
        school.upgrade_requested_at = timezone.now()
        school.save(update_fields=["upgrade_requested_at"])
        account_services.record_event(actor, f"{school.name} asked for the Standard plan", school)
    return school


def mark_seen():
    School.objects.filter(unseen=True).update(unseen=False)


@transaction.atomic
def set_registration_open(*, actor, school, is_open):
    if school.registration_open != is_open:
        school.registration_open = is_open
        school.save(update_fields=["registration_open"])
        account_services.record_event(actor, f"Online registration was {'opened' if is_open else 'closed'} at {school.name}", school)
    return school


@transaction.atomic
def set_teacher_registration_open(*, actor, school, is_open):
    if school.teacher_registration_open != is_open:
        school.teacher_registration_open = is_open
        school.save(update_fields=["teacher_registration_open"])
        account_services.record_event(actor, f"Teacher registration was {'opened' if is_open else 'closed'} at {school.name}", school)
    return school


@transaction.atomic
def set_enrollment_year(*, actor, school, year):
    if school.enrollment_year != year:
        school.enrollment_year = year
        school.save(update_fields=["enrollment_year"])
        account_services.record_event(actor, f"Registration was set to {year or 'the current school year'} at {school.name}", school)
    return school


@transaction.atomic
def set_school_status(*, actor, school, status):
    if school.status != status:
        school.status = status
        school.save(update_fields=["status"])
        verb = "suspended" if status == School.Status.SUSPENDED else "reactivated"
        account_services.record_event(actor, f"{school.name} was {verb}", school)
    return school


@transaction.atomic
def update_school(*, actor, school, data):
    """The super admin's changes. The product and the registration link never change."""
    if "status" in data:
        set_school_status(actor=actor, school=school, status=data.pop("status"))
    if "plan" in data:
        set_school_plan(actor=actor, school=school, plan=data.pop("plan"))
    return update_school_details(actor=actor, school=school, data=data)


@transaction.atomic
def update_own_school(*, actor, school, data):
    """The school admin's changes."""
    if "enrollment_year" in data:
        set_enrollment_year(actor=actor, school=school, year=data.pop("enrollment_year"))
    if "registration_open" in data:
        set_registration_open(actor=actor, school=school, is_open=data.pop("registration_open"))
    if "teacher_registration_open" in data:
        set_teacher_registration_open(actor=actor, school=school, is_open=data.pop("teacher_registration_open"))
    return update_school_details(actor=actor, school=school, data=data)


@transaction.atomic
def update_school_details(*, actor, school, data):
    changed = [field for field, value in data.items() if getattr(school, field) != value]
    if changed:
        for field in changed:
            setattr(school, field, data[field])
        school.save(update_fields=changed)
        account_services.record_event(actor, f"{actor.name} changed the school details ({', '.join(changed)})", school)
    return school


MAX_LOGO_BYTES = 1024 * 1024
LOGO_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}  # no SVG: it can carry script


@transaction.atomic
def set_logo(*, actor, upload, school=None):
    """The actor's own school, or the one the super admin has open."""
    school = school or actor.school
    if upload.size > MAX_LOGO_BYTES:
        raise ValidationError({"file": "The logo is larger than 1 MB."})
    data = upload.read()
    content_type = next((t for start, t in LOGO_TYPES.items() if data.startswith(start)), None)
    if content_type is None:
        raise ValidationError({"file": "Upload a PNG or JPG image."})
    SchoolLogo.objects.update_or_create(school=school, defaults={"content_type": content_type, "data": data})
    account_services.record_event(actor, "Changed the school logo", school=school)


# ---------- the super admin's Trash ----------
@transaction.atomic
def trash_school(*, actor, school):
    """Nobody of the school can log in from now on, and its public forms close. Nothing is erased."""
    if school.deleted_at is None:
        school.deleted_at = timezone.now()
        school.save(update_fields=["deleted_at"])
        account_services.record_event(actor, f"{school.name} was moved to the Trash", school)
    return school


@transaction.atomic
def untrash_school(*, actor, school):
    if school.deleted_at is not None:
        school.deleted_at = None
        school.save(update_fields=["deleted_at"])
        account_services.record_event(actor, f"{school.name} was brought back from the Trash", school)
    return school


@transaction.atomic
def erase_school(*, actor, school, name):
    """Cannot be undone. The caller has checked the super admin's password."""
    from . import backup

    school = School.objects.select_for_update().get(pk=school.pk)
    if school.deleted_at is None:
        raise ValidationError({"detail": "Move the school to the Trash first."})
    if timezone.now() < school.erasable_at:
        raise ValidationError({"detail": f"This opens after {School.TRASH_DAYS} days in the Trash."})
    if school.backed_up_at is None or school.backed_up_at < school.deleted_at:
        raise ValidationError({"detail": "Download a backup first. It must be made after the school went to the Trash."})
    if name != school.name:
        raise ValidationError({"name": "Type the school's name exactly as shown."})
    backup.erase(school)
    account_services.record_event(actor, f"{name} ({school.product}) was deleted forever")
