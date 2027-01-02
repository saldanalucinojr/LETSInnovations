import logging
import secrets
from datetime import timedelta
from smtplib import SMTPException

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from insights.models import DailyCount
from insights.services import count
from schools.models import School

from . import roles, selectors
from .models import AuditEvent, EmailCode, EmployeeDetails, SignupRequest, TeacherRegistration, User

logger = logging.getLogger(__name__)


class InvalidCredentials(Exception):
    pass


class NotAllowed(Exception):
    """Correct password, but this account has no dashboard."""


class SelfChange(Exception):
    """A school admin tried to suspend, demote or remove their own account."""


def record_event(actor, text, school=None):
    AuditEvent.objects.create(actor=actor, school=school, text=text[:300])


def has_dashboard(user):
    """Super admins and users with a role of their own client's product have a dashboard; anyone else does not."""
    return user.is_active and (user.is_superuser or user.groups.filter(name__in=roles.PRODUCT_ROLES[user.school.product]).exists())


# ---------- authentication ----------
def login_dashboard_user(*, email, password):
    """Check the password first, then the role, so a wrong password never reveals which accounts exist."""
    user = authenticate(email=email, password=password)
    if user is None:
        raise InvalidCredentials
    if not has_dashboard(user):
        raise NotAllowed
    user.last_login = timezone.now()
    if user.status == User.Status.INVITED:
        user.status = User.Status.ACTIVE
    user.save(update_fields=["last_login", "status"])
    if user.school_id:
        count(DailyCount.Kind.LOGIN, school=user.school)
    return user


def issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    return str(refresh.access_token), str(refresh)


def rotate_tokens(raw_refresh):
    """Swap a valid refresh token for a new pair. Only a user who still has a dashboard may refresh."""
    token = RefreshToken(raw_refresh)
    user = User.objects.select_related("school").filter(pk=token["user_id"]).first()
    if user is None or not has_dashboard(user):
        raise TokenError("User cannot use the dashboard")
    serializer = TokenRefreshSerializer(data={"refresh": raw_refresh})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data["access"], serializer.validated_data["refresh"]


# An open dashboard checks in every minute, so a user counts as online until they miss two check-ins.
ONLINE_FOR = timedelta(seconds=150)
SEEN_EVERY = timedelta(seconds=30)  # how often last_seen is written, so busy pages do not write on every request


def mark_seen(user):
    now = timezone.now()
    if user.last_seen is None or now - user.last_seen > SEEN_EVERY:
        User.objects.filter(pk=user.pk).update(last_seen=now)


def is_online(user):
    return user.last_seen is not None and timezone.now() - user.last_seen < ONLINE_FOR


def revoke_refresh_token(raw_refresh):
    try:
        token = RefreshToken(raw_refresh)
        # Logging out shows them offline at once, while "last active" stays close to when they left.
        User.objects.filter(pk=token["user_id"], last_seen__isnull=False).update(last_seen=timezone.now() - ONLINE_FOR)
        token.blacklist()
    except TokenError:
        pass  # already expired or revoked: nothing left to revoke


# ---------- school users ----------
def _set_role(user, role):
    user.groups.set([Group.objects.get(name=role)])


def _apply_status(user, status):
    if status == User.Status.SUSPENDED:
        user.status = User.Status.SUSPENDED
    else:  # reactivate: someone who never logged in goes back to Invited
        user.status = User.Status.ACTIVE if user.last_login else User.Status.INVITED


_PASSWORD_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"  # no 0/O, 1/l/I: easy to read out or type


def make_temporary_password():
    """For a school brought back from a backup: its admin has no password, and nobody is there to choose one."""
    while True:
        candidate = "".join(secrets.choice(_PASSWORD_CHARS) for _ in range(12))
        if any(c.isupper() for c in candidate) and any(c.islower() for c in candidate) and any(c.isdigit() for c in candidate):
            return candidate


def revoke_all_sessions(user):
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


@transaction.atomic
def create_school_user(*, actor, name, email, school, role, password="", password_hash="", **details):  # details: name parts, contact number
    """password is what the admin typed for them. password_hash is the one they chose on an online form; a typed one replaces it."""
    if not password and not password_hash:
        raise ValueError("A log in needs a password.")
    user = User(email=selectors.login_for(school, email.strip().lower()), password=password_hash, name=name, school=school, status=User.Status.INVITED, **details)
    if password:
        user.set_password(password)
    user.save()
    _set_role(user, role)
    record_event(actor, f"{name} was added to {school.name} as {role}", school)
    return user


@transaction.atomic
def reset_user_password(*, actor, user, password):
    """Give a school user a new password, and end their sessions."""
    first = not user.has_usable_password()  # an uploaded student has none until they ask for it
    user.set_password(password)
    user.save(update_fields=["password"])
    revoke_all_sessions(user)
    record_event(actor, f"The password for {user.name} was {'given' if first else 'reset'} at {user.school.name}", user.school)


SIGNUP_DAYS = 7


MAX_SIGNUPS_A_DAY = 200  # for the whole site, so a flood of false sign-ups stops somewhere


class SignupsFull(Exception):
    pass


class EmailTaken(Exception):
    pass


class SchoolTaken(Exception):
    pass


def purge_stale_signups():
    SignupRequest.objects.filter(created_at__lt=timezone.now() - timedelta(days=SIGNUP_DAYS)).delete()


def request_signup(*, product, name, first_name, middle_name, last_name, school_name, school_email, school_phone, school_tin, school_address, school_barangay, school_city, school_province, email, password):
    """Keep the request apart from the users. Only the hash of the password is stored."""
    purge_stale_signups()
    return SignupRequest.objects.create(
        product=product, name=name, first_name=first_name, middle_name=middle_name, last_name=last_name, school_name=school_name, school_email=school_email, school_phone=school_phone, school_tin=school_tin, school_address=school_address, school_barangay=school_barangay, school_city=school_city, school_province=school_province, email=email, password=make_password(password)
    )


def signup_waiting(email, password):
    """True when this log in name and password belong to a request nobody has answered yet."""
    request = SignupRequest.objects.filter(email__iexact=email.strip()).first()
    return bool(request) and check_password(password, request.password)


CODE_MINUTES = 10
CODE_TRIES = 5
CODE_WAIT_SECONDS = 60
CODES_A_DAY = 5  # for one school email


class EmailUsed(Exception):
    """This school email already has an account, or a request that waits, in this product."""


class CodeWait(Exception):
    pass


class WrongCode(Exception):
    pass


class MailFailed(Exception):
    pass


def _code_hash(email, product, code):
    return salted_hmac("accounts.emailcode", f"{email}|{product}|{code}", algorithm="sha256").hexdigest()


@transaction.atomic
def send_code(*, email, product, school_name):
    """Sends a new code. Nothing is kept when the email cannot be sent."""
    now = timezone.now()
    EmailCode.objects.filter(sent_at__lt=now - timedelta(days=2)).delete()
    row, new = EmailCode.objects.select_for_update().get_or_create(email=email, product=product, defaults={"expires_at": now, "sent_at": now})
    sends = row.sends if timezone.localdate(row.sent_at) == timezone.localdate(now) else 0
    if not new and (now - row.sent_at).total_seconds() < CODE_WAIT_SECONDS:
        raise CodeWait("A code was just sent. Wait a minute before asking for another.")
    if sends >= CODES_A_DAY:
        raise CodeWait("Too many codes were sent to this email today. Try again tomorrow.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    row.code, row.tries, row.sends = _code_hash(email, product, code), 0, sends + 1
    row.sent_at, row.expires_at = now, now + timedelta(minutes=CODE_MINUTES)
    row.save()
    try:
        send_mail(f"Your LETS Innovations code is {code}",
                  f"Type this code to register {school_name}: {code}\n\nIt works for {CODE_MINUTES} minutes. If you did not ask for it, ignore this email.",
                  None, [email])
    except (SMTPException, OSError) as e:
        logger.warning("The sign-up code was not sent: %s", type(e).__name__)
        raise MailFailed from e


@transaction.atomic
def code_is_right(*, email, product, code):
    """A wrong guess is counted and kept, so this answers False and raises nothing."""
    row = EmailCode.objects.select_for_update().filter(email=email, product=product).first()
    if row is None or row.expires_at < timezone.now() or row.tries >= CODE_TRIES:
        return False
    if constant_time_compare(row.code, _code_hash(email, product, code)):
        return True
    row.tries += 1
    row.save(update_fields=["tries"])
    return False


def register_client(*, email_code="", **data):
    """Without a code, sends one to the school email and returns None. With the right code, an Accounting System client
    starts its Trial at once and a school for the School Information System waits for approval. True when they can log in now."""
    if selectors.signups_since(timezone.now() - timedelta(days=1)) >= MAX_SIGNUPS_A_DAY:
        raise SignupsFull
    email, product = data["school_email"], data["product"]
    purge_stale_signups()
    if selectors.school_email_used(email, product):
        raise EmailUsed
    if not email_code:
        send_code(email=email, product=product, school_name=data["school_name"])
        return None
    if not code_is_right(email=email, product=product, code=email_code):
        raise WrongCode
    with transaction.atomic():
        # Taking the code's row first means one code makes one account, however many times it is sent.
        if not EmailCode.objects.filter(email=email, product=product).delete()[0]:
            raise WrongCode
        signup = request_signup(**data)
        if signup.product != School.Product.ACCOUNTING:
            return False
        school = approve_signup(actor=None, signup=signup).school
        school.unseen = True
        school.save(update_fields=["unseen"])
        return True


@transaction.atomic
def approve_signup(*, actor, signup):
    """Make the school (Trial plan) and its first user, then drop the request."""
    from schools import services as school_services
    from schools.models import School

    if User.objects.filter(email__iexact=signup.email).exists():
        raise EmailTaken
    if School.objects.filter(name__iexact=signup.school_name, product=signup.product).exists():
        raise SchoolTaken
    school = school_services.create_school(
        actor=actor, product=signup.product, name=signup.school_name, plan=School.Plan.TRIAL, email=signup.school_email, phone=signup.school_phone,
        tin=signup.school_tin, address=signup.school_address,
        barangay=signup.school_barangay, city=signup.school_city, province=signup.school_province,
    )
    user = User(email=signup.email, name=signup.name, first_name=signup.first_name, middle_name=signup.middle_name,
                last_name=signup.last_name, school=school, status=User.Status.ACTIVE, password=signup.password)
    user.save()
    role = roles.PRODUCT_ADMIN[signup.product]
    _set_role(user, role)
    record_event(actor or user, f"{user.name} was approved as {role} of {school.name}" if actor else f"{user.name} registered {school.name} on a {School.TRIAL_DAYS}-day Trial", school)
    signup.delete()
    return user


@transaction.atomic
def deny_signup(*, actor, signup):
    record_event(actor, f"The account request from {signup.name} for {signup.school_name} was denied")
    signup.delete()


class SamePassword(Exception):
    pass


@transaction.atomic
def change_own_password(*, user, password):
    """Validate and save the user's own new password. Raises ValidationError (weak) or SamePassword."""
    validate_password(password, user)
    if user.check_password(password):
        raise SamePassword
    user.set_password(password)
    user.save(update_fields=["password"])
    revoke_all_sessions(user)


@transaction.atomic
def update_school_user(*, actor, user, data):
    status_before = user.status
    if "name" in data and data["name"] != user.name:
        user.name = data["name"]
        user.first_name = user.middle_name = user.last_name = ""  # a typed full name makes the parts stale
    for key in ("first_name", "middle_name", "last_name", "contact_number"):
        if key in data:
            setattr(user, key, data[key])
    if "email" in data:
        user.email = selectors.login_for(user.school, data["email"].strip().lower())
    if "school" in data:
        user.school = data["school"]
    if "status" in data:
        _apply_status(user, data["status"])
    user.save()
    if "role" in data:
        _set_role(user, data["role"])
    if user.status != status_before:
        verb = "suspended" if user.status == User.Status.SUSPENDED else "reactivated"
        record_event(actor, f"{user.name} was {verb} at {user.school.name}", user.school)
    else:
        record_event(actor, f"{user.name} was updated at {user.school.name}", user.school)
    return user


@transaction.atomic
def delete_school_user(*, actor, user):
    school = user.school
    text = f"{user.name} was removed from {school.name}"
    user.delete()
    record_event(actor, text, school)


# ---------- school admin: own school only ----------
# The school is always the actor's own. It is never read from a request, so a school admin cannot reach another school.
def _guard_self(actor, user, data=None):
    if actor.pk != user.pk:
        return
    if data is None or any(k in data for k in ("role", "status")):
        raise SelfChange


def _save_employee(user, role, employee):
    if employee and role in roles.STAFF_ROLES:  # parents and students have no employee record
        EmployeeDetails.objects.update_or_create(user=user, defaults=employee)


@transaction.atomic
def create_user_in_own_school(*, actor, name, email, role, employee=None, **details):
    user = create_school_user(actor=actor, name=name, email=email, school=actor.school, role=role, **details)
    _save_employee(user, role, employee)
    return user


# ---------- teachers who register themselves ----------
class RegistrationRefused(Exception):
    """Its text tells the person why."""


def teacher_registration_open(school):
    return school.teacher_registration_open and school.usable


@transaction.atomic
def submit_teacher_registration(*, school, email, password, employee, **details):
    """From the public form. The school is the one in the link."""
    from enrollment.services import MAX_PENDING, new_transaction_no  # enrollment imports this module

    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limits below hold
    waiting = TeacherRegistration.objects.filter(school=school)
    if not teacher_registration_open(school):
        raise RegistrationRefused("Teacher registration is closed. Contact the school.")
    if waiting.count() >= MAX_PENDING:
        raise RegistrationRefused("The school cannot take more online registrations right now. Contact the school.")
    if waiting.filter(email=email).exists():
        raise RegistrationRefused("A registration with this email or username is already waiting. Contact the school to correct it.")
    number = new_transaction_no()
    while waiting.filter(number=number).exists():
        number = new_transaction_no()
    return TeacherRegistration.objects.create(school=school, number=number, email=email, password=make_password(password), **details, **employee)


def _lock_teacher_registration(actor, pk):
    registration = TeacherRegistration.objects.select_for_update().filter(school_id=actor.school_id, pk=pk).first()
    if registration is None:
        raise RegistrationRefused("Someone else already checked this registration.")
    return registration


@transaction.atomic
def approve_teacher_registration(*, actor, pk, **data):
    """data is the registration as the school admin corrected it. A password in it replaces the one the teacher chose."""
    registration = _lock_teacher_registration(actor, pk)
    made = create_user_in_own_school(actor=actor, password_hash=registration.password, **data)
    agreed = timezone.localdate(registration.created_at)
    record_event(actor, f"{data['name']} registered online and agreed to the privacy notice on {agreed}", actor.school)
    registration.delete()
    return made


@transaction.atomic
def remove_teacher_registration(*, actor, pk):
    registration = _lock_teacher_registration(actor, pk)
    record_event(actor, f"{actor.name} removed the teacher registration of {registration.name}", actor.school)
    registration.delete()


@transaction.atomic
def update_user_in_own_school(*, actor, user, data):
    _guard_self(actor, user, data)
    employee = data.get("employee")
    role = data.get("role") or user.role
    data = {k: v for k, v in data.items() if k in ("name", "first_name", "middle_name", "last_name", "contact_number", "email", "role", "status")}
    update_school_user(actor=actor, user=user, data=data)
    _save_employee(user, role, employee)
    return user


def delete_user_in_own_school(*, actor, user):
    _guard_self(actor, user)
    delete_school_user(actor=actor, user=user)
