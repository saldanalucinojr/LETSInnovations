from rest_framework.permissions import SAFE_METHODS, BasePermission

from . import roles


class IsSuperAdmin(BasePermission):
    """Only an active user with is_superuser may use the dashboard API. Group membership never grants this."""

    message = "Only a super admin can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_superuser and user.is_active)


class IsSchoolAdmin(BasePermission):
    """An active School admin who belongs to a school. Super admins use the super admin API instead."""

    message = "Only a school admin can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not user.is_superuser
            and user.school_id
            and user.groups.filter(name=roles.SCHOOL_ADMIN).exists()
        )


def _school_role(role, who):
    class _Permission(BasePermission):
        message = f"Only {who} can do this."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                        and user.groups.filter(name=role).exists())

    return _Permission


IsStudent = _school_role(roles.STUDENT, "a student")
IsParent = _school_role(roles.PARENT, "a parent")
IsTeacher = _school_role(roles.TEACHER, "a teacher")
IsRegistrar = _school_role(roles.REGISTRAR, "a registrar")


def _locked_by_plan(school, request, view):
    """Why a school on Trial may not do this, or None. A view says what a Trial gets with `trial`: "all", "read" (look only),
    "always" (even after the Trial ends), and nothing at all means the page is locked."""
    allowed = getattr(view, "trial", None)
    if not school.limited or allowed == "always":
        return None
    if allowed is None or (allowed == "read" and request.method not in SAFE_METHODS):
        return "This needs the Standard plan."
    if school.trial_over and request.method not in SAFE_METHODS:
        return "Your Trial has ended. You can view your records, but not change them. Ask for the Standard plan."
    return None


def _accounting_role(who, *names):
    """The role alone is not enough: the client itself must be registered for the Accounting System."""

    class _Permission(BasePermission):
        message = f"Only {who} can do this."

        def has_permission(self, request, view):
            user = request.user
            if not (user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                    and user.school.product == "Accounting" and user.groups.filter(name__in=names).exists()):
                return False
            if locked := _locked_by_plan(user.school, request, view):
                self.message = locked
                return False
            return True

    return _Permission


IsAccountingAdmin = _accounting_role("the accounting admin", roles.ACCOUNTING_ADMIN)
IsAccountingUser = _accounting_role("the accounting admin or a finance officer", roles.ACCOUNTING_ADMIN, *roles.ACCOUNTING_STAFF)
IsFinanceOfficer = _accounting_role("a finance officer", roles.FINANCE_OFFICER)
IsPayer = _accounting_role("a student or other payer", roles.PAYER)
IsEmployee = _accounting_role("an employee", roles.EMPLOYEE)


class IsCashier(BasePermission):
    """An active Cashier who belongs to a school. Every cashier query is then filtered by that school."""

    message = "Only a cashier can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not user.is_superuser
            and user.school_id
            and user.groups.filter(name=roles.CASHIER).exists()
        )
