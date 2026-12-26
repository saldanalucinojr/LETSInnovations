from accounts import roles
from rest_framework.permissions import SAFE_METHODS, BasePermission


def _has_role(request, names):
    user = request.user
    return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                and user.groups.filter(name__in=names).exists())


class IsEnrollmentStaff(BasePermission):
    """The school admin or a registrar of a school."""

    message = "Only a school admin or a registrar can do this."

    def has_permission(self, request, view):
        return _has_role(request, [roles.SCHOOL_ADMIN, roles.REGISTRAR])


class ReadInSchoolWriteByEnrollmentStaff(IsEnrollmentStaff):
    """Any role of a school may read. Which students each one sees is decided in the selector."""

    def has_permission(self, request, view):
        return _has_role(request, roles.ROLE_NAMES) if request.method in SAFE_METHODS else super().has_permission(request, view)
