from django.contrib.auth import authenticate
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from . import roles
from .models import AuditEvent, User


class InvalidCredentials(Exception):
    pass


class NotAllowed(Exception):
    """Correct password, but this account has no dashboard."""


class SelfChange(Exception):
    """A school admin tried to suspend, demote or remove their own account."""


def record_event(actor, text, school=None):
    AuditEvent.objects.create(actor=actor, school=school, text=text[:300])


def has_dashboard(user):
    """Super admins, school admins and cashiers have a dashboard. Accountants and registrars do not yet."""
    return user.is_active and (user.is_superuser or user.groups.filter(name__in=[roles.SCHOOL_ADMIN, roles.CASHIER]).exists())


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
        user.status = User.Status.ACTIVE  # first successful login accepts the invitation
    user.save(update_fields=["last_login", "status"])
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


def revoke_refresh_token(raw_refresh):
    try:
        RefreshToken(raw_refresh).blacklist()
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


@transaction.atomic
def create_school_user(*, actor, name, email, school, role, password=None):
    """With a password the user can log in at once. Without one they are Invited and need a setup link."""
    user = User.objects.create_user(
        email=email, password=password or None, name=name, school=school,
        status=User.Status.ACTIVE if password else User.Status.INVITED,
    )
    _set_role(user, role)
    record_event(actor, f"{name} was added to {school.name} as {role}" if password else f"{name} was invited to {school.name} as {role}", school)
    return user


@transaction.atomic
def reset_user_password(*, actor, user, password):
    """Set a new password for a school user and sign them out everywhere. An invited user becomes active."""
    validate_password(password, user)
    user.set_password(password)
    if user.status == User.Status.INVITED:
        user.status = User.Status.ACTIVE
    user.save(update_fields=["password", "status"])
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)
    record_event(actor, f"The password for {user.name} was reset at {user.school.name}", user.school)


@transaction.atomic
def update_school_user(*, actor, user, data):
    status_before = user.status
    if "name" in data:
        user.name = data["name"]
    if "email" in data:
        user.email = data["email"].strip().lower()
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


def create_user_in_own_school(*, actor, name, email, role):
    return create_school_user(actor=actor, name=name, email=email, school=actor.school, role=role)


def update_user_in_own_school(*, actor, user, data):
    _guard_self(actor, user, data)
    data = {k: v for k, v in data.items() if k in ("name", "email", "role", "status")}
    return update_school_user(actor=actor, user=user, data=data)


def delete_user_in_own_school(*, actor, user):
    _guard_self(actor, user)
    delete_school_user(actor=actor, user=user)


# ---------- password setup for invited users ----------
class NotInvited(Exception):
    """Setup links exist only for invited users. An admin must never be able to take over a working account."""


class InvalidSetupLink(Exception):
    pass


def create_setup_link(*, actor, user):
    if user.status != User.Status.INVITED:
        raise NotInvited
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    record_event(actor, f"A password setup link was created for {user.name} at {user.school.name}", user.school)
    return uid, token


def set_password_from_link(*, uid, token, password):
    """Raises InvalidSetupLink for any bad, expired or used link, and ValidationError for a weak password."""
    try:
        user = User.objects.select_related("school").get(pk=urlsafe_base64_decode(uid).decode())
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        raise InvalidSetupLink
    if user.status != User.Status.INVITED or not user.is_active or not default_token_generator.check_token(user, token):
        raise InvalidSetupLink
    validate_password(password, user)
    user.set_password(password)
    user.save(update_fields=["password"])
    return user
