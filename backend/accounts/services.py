from django.contrib.auth import authenticate
from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import AuditEvent, User


class InvalidCredentials(Exception):
    pass


class NotSuperAdmin(Exception):
    pass


def record_event(actor, text):
    AuditEvent.objects.create(actor=actor, text=text[:300])


# ---------- authentication ----------
def login_super_admin(*, email, password):
    """Check the password first, then the role, so a wrong password never reveals which accounts exist."""
    user = authenticate(email=email, password=password)
    if user is None:
        raise InvalidCredentials
    if not user.is_superuser:
        raise NotSuperAdmin
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    return user


def issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    return str(refresh.access_token), str(refresh)


def rotate_tokens(raw_refresh):
    """Swap a valid refresh token for a new pair. Only a currently valid super admin may refresh."""
    token = RefreshToken(raw_refresh)
    user = User.objects.select_related("school").filter(pk=token["user_id"]).first()
    if user is None or not (user.is_superuser and user.is_active):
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
def create_school_user(*, actor, name, email, school, role):
    user = User.objects.create_user(email=email, password=None, name=name, school=school, status=User.Status.INVITED)
    _set_role(user, role)
    record_event(actor, f"{name} was invited to {school.name} as {role}")
    return user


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
        record_event(actor, f"{user.name} was {verb} at {user.school.name}")
    else:
        record_event(actor, f"{user.name} was updated at {user.school.name}")
    return user


@transaction.atomic
def delete_school_user(*, actor, user):
    text = f"{user.name} was removed from {user.school.name}"
    user.delete()
    record_event(actor, text)
