from rest_framework.permissions import BasePermission


class IsSuperAdmin(BasePermission):
    """Only an active user with is_superuser may use the dashboard API. Group membership never grants this."""

    message = "Only a super admin can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_superuser and user.is_active)
