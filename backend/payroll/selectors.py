from django.db.models import Count, Exists, OuterRef, Sum
from django.shortcuts import get_object_or_404

from accounts import selectors as account_selectors

from .models import Employee, EmployeeRegistration, Payroll, Payslip

GOVERNMENT = [("SSS", "sss"), ("PhilHealth", "philhealth"), ("Pag-IBIG", "pagibig")]


def employees_of(school_id):
    """Those who still work there."""
    return Employee.objects.filter(school_id=school_id, removed_at=None)


def removed_employees_of(school_id):
    return Employee.objects.filter(school_id=school_id, removed_at__isnull=False)


def with_login(employees):
    return employees.select_related("user").prefetch_related("user__groups").annotate(has_payslips=Exists(Payslip.objects.filter(employee=OuterRef("pk"))))


def username_taken(username, exclude_user=None):
    return account_selectors.email_taken(username, exclude_id=exclude_user) or account_selectors.signup_taken(username)


def username_waiting(username):
    """Log in names are shared by all schools, so a registration waiting at another one counts too."""
    return EmployeeRegistration.objects.filter(username__iexact=username).exists()


def registrations_of(school_id):
    """The employee registrations that wait to be checked. on_file is the employee of the same name, if any."""
    waiting = list(EmployeeRegistration.objects.filter(school_id=school_id))
    by_name = {e.name.lower(): e for e in employees_of(school_id)} if waiting else {}
    for w in waiting:
        w.on_file = by_name.get(w.name.lower())
    return waiting


def payrolls_of(school_id):
    return Payroll.objects.filter(school_id=school_id).select_related("created_by", "finalized_by", "salaries", "government").annotate(
        people=Count("payslips"), gross=Sum("payslips__gross"), net=Sum("payslips__net"))


def payslips_of(school_id):
    return Payslip.objects.filter(payroll__school_id=school_id).select_related("payroll", "employee")


def government_shares(payslips):
    """What the school sends to each agency for these payslips: taken from the employees, and added by the school."""
    total = lambda field: sum(getattr(p, field) for p in payslips)  # noqa: E731
    rows = [{"agency": name, "employees": total(field), "school": total(f"{field}_employer")} for name, field in GOVERNMENT]
    rows.append({"agency": "BIR withholding tax", "employees": total("tax"), "school": 0})
    return [{**r, "total": r["employees"] + r["school"]} for r in rows]


def payslips_of_employee_or_404(user):
    """Everything an employee may see: their own record and their own payslips, once final."""
    employee = get_object_or_404(employees_of(user.school_id), user=user)
    slips = payslips_of(user.school_id).filter(employee=employee, payroll__status=Payroll.Status.FINAL).order_by("-payroll__end", "-id")
    return {"school": user.school, "employee": employee, "payslips": slips}
