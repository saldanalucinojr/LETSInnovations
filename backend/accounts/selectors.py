import re

from django.apps import apps
from django.db.models import Exists, OuterRef, ProtectedError
from django.db.models.deletion import Collector
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404

from schools.models import School

from .roles import PRODUCT_ROLES, STAFF_ROLES
from .models import AuditEvent, EmployeeDetails, SignupRequest, TeacherRegistration, User


def school_users():
    """Users that belong to a school that is not in the Trash. Super admins are deliberately never returned by the dashboard API."""
    return User.objects.filter(is_superuser=False, school__deleted_at=None).select_related("school").prefetch_related("groups").order_by("name", "id")


def list_school_users(school_id=None):
    qs = school_users().exclude(school__is_demo=True)
    return qs.filter(school_id=school_id) if school_id else qs


def get_school_user_or_404(user_id):
    return get_object_or_404(school_users().exclude(school__is_demo=True), pk=user_id)


def has_kept_records(user):
    """Named on records that must keep the name, such as a receipt they issued, so the account cannot be deleted or moved."""
    try:
        Collector(using=user._state.db).collect([user])
    except ProtectedError:
        return True
    return False


# Registrations that wait for an answer, and the field that holds the log in name the person chose.
WAITING = [("accounts.SignupRequest", "email", {}), ("accounts.TeacherRegistration", "email", {}), ("enrollment.Application", "username", {"status": "Pending"}),
           ("accounting.Registration", "username", {}), ("payroll.EmployeeRegistration", "username", {})]


def email_taken(email, exclude_id=None, registration=None):
    """Log in names are shared by all schools, so one that waits in a registration at any school is taken too.
    exclude_id is the user, and registration the waiting one, that may keep the name."""
    name = email.strip()
    owner = User.objects.filter(email__iexact=name).values_list("pk", flat=True).first()
    if owner:
        return owner != exclude_id
    for label, field, waiting in WAITING:
        rows = apps.get_model(label).objects.filter(**{f"{field}__iexact": name}, **waiting)
        if registration and registration._meta.label == label:
            rows = rows.exclude(pk=registration.pk)
        if rows.exists():
            return True
    return False


def login_refused(name, exclude_id=None, registration=None):
    """Whether someone may not type this log in name: it is taken, or it has 12 digits like an LRN, which only the system
    gives, to the student it belongs to. Someone who has such a name already keeps it."""
    if email_taken(name, exclude_id, registration):
        return True
    return bool(re.fullmatch(r"[0-9]{12}", name.strip())) and not registration and not User.objects.filter(pk=exclude_id, email=name.strip()).exists()


def logins_taken(names):
    """Which of these names, all in small letters, are taken: email_taken for a whole list at once."""
    taken = set(User.objects.filter(email__in=names).values_list("email", flat=True))
    for label, field, waiting in WAITING:
        rows = apps.get_model(label).objects.annotate(wanted=Lower(field)).filter(wanted__in=names, **waiting)
        taken.update(rows.values_list("wanted", flat=True))
    return taken


def free_login(name):
    """name, or name-2 and so on. Log in names are shared by all schools, so another one may already use it."""
    login, n = name, 2
    while email_taken(login):
        login, n = f"{name}-{n}", n + 1
    return login


def login_for(school, name):
    """name as it is saved. A demo school's log ins get their own ending, so a visitor never takes the name of a real person."""
    ending = f".demo-{school.pk}"
    if not school.is_demo or ending in name:
        return name
    return free_login(re.sub(r"[^a-z0-9._-]", "", name.lower().split("@")[0])[:24] + ending)


def signups_since(moment):
    """Requests that wait, and the schools made since then."""
    return SignupRequest.objects.filter(created_at__gte=moment).count() + School.objects.filter(created_at__gte=moment, is_demo=False).count()


def school_email_used(email, product):
    """One school email, one account in each product. Schools in the Trash count too."""
    return (School.objects.filter(email__iexact=email, product=product).exists()
            or SignupRequest.objects.filter(school_email__iexact=email, product=product).exists())


def signup_school_taken(name, product):
    return SignupRequest.objects.filter(school_name__iexact=name.strip(), product=product).exists()


def _plain(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def pending_signups():
    """Oldest first. similar_school names a client whose name looks the same apart from spacing or punctuation."""
    requests = list(SignupRequest.objects.all())
    clients = [((product, _plain(n)), n) for product, n in School.objects.values_list("product", "name")]
    for r in requests:
        plain = (r.product, _plain(r.school_name))
        r.similar_school = next((n for p, n in clients if p == plain), "")
    return requests


def get_signup_or_404(pk):
    return get_object_or_404(SignupRequest, pk=pk)


def role_names(product=School.Product.SIS):
    return PRODUCT_ROLES[product]


def recent_events(limit=20):
    return AuditEvent.objects.exclude(school__is_demo=True)[:limit]


# ---------- tenant-scoped reads for a school admin: every query filters by the caller's school ----------
def users_of_school(school_id):
    return school_users().filter(school_id=school_id)


def staff_of_school(school_id):
    return users_of_school(school_id).filter(groups__name__in=STAFF_ROLES).order_by("name")


def get_user_of_school_or_404(school_id, user_id):
    """A user from another school is a 404, the same as a user that does not exist."""
    return get_object_or_404(users_of_school(school_id), pk=user_id)


def employee_of(user):
    """The user's employee details, blank when none were saved. Pass a user already scoped to the caller's school."""
    return EmployeeDetails.objects.filter(user=user).first() or EmployeeDetails(user=user)


def teacher_registrations_of(school_id):
    """Teachers who sent the online form and wait to be added. on_file: someone of the same name already works there."""
    same_name = User.objects.filter(school_id=OuterRef("school_id"), groups__name__in=STAFF_ROLES, first_name__iexact=OuterRef("first_name"), last_name__iexact=OuterRef("last_name"))
    return TeacherRegistration.objects.filter(school_id=school_id).annotate(on_file=Exists(same_name))


def find_teacher_registration(school_id, pk):
    return teacher_registrations_of(school_id).filter(pk=pk).first()


def get_teacher_registration_or_404(school_id, pk):
    """Another school's registration is a 404, the same as one that does not exist."""
    return get_object_or_404(teacher_registrations_of(school_id), pk=pk)


def recent_events_of_school(school_id, limit=20):
    return AuditEvent.objects.filter(school_id=school_id)[:limit]
