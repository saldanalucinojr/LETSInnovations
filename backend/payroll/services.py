from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from accounting.models import Expense, ExpensePayment
from accounting.services import LIMIT, ListRefused, RuleBroken, name_logins, next_number, create_expense, update_contact, warn_of_namesake
from accounts import roles, services as account_services
from accounts.models import User
from accounts.services import record_event
from enrollment.services import MAX_PENDING, new_transaction_no
from schools.models import School

from . import rates, selectors
from .models import Employee, EmployeeRegistration, Payroll, Payslip


def _lock_school(school_id):
    """Always the first lock, so two changes at once wait for each other and never deadlock."""
    School.objects.select_for_update().get(pk=school_id)


# ---------- employees ----------
def _only_admin(user):
    if user.role != roles.ACCOUNTING_ADMIN:
        raise RuleBroken("Only the Accounting admin can do this for a finance officer.")


def _is_officer(employee):
    """Whether their log in opens, or would open, the whole Accounting System."""
    return (employee.user.role if employee.user else employee.position) == roles.FINANCE_OFFICER


@transaction.atomic
def create_employee(user, *, staff=None, username="", password="", password_hash="", warn=False, **data):
    """username and password make their log in. password_hash is one they chose themselves on the online form.
    staff is a finance officer who already has a log in and now gets a salary too. They must already be known to
    belong to the user's school. warn: raise LooksDuplicate when the name is already on file."""
    school = user.school
    if staff or data["position"] == roles.FINANCE_OFFICER:
        _only_admin(user)
        if not staff and not username:
            raise RuleBroken("Type a username and password. A finance officer needs them to work.")
    if bool(username) != bool(password or password_hash):
        raise RuleBroken("Type both the username and the password, or leave both blank.")
    _lock_school(school.pk)  # two people cannot take the same ID
    if staff:
        if Employee.objects.filter(user=staff).exists():
            raise RuleBroken("This finance officer already has a salary.")
        data |= {"user": staff, "position": roles.FINANCE_OFFICER}
    if warn:
        warn_of_namesake(Employee.objects.filter(school=school), data["name"], "An employee")
    taken = set(Employee.objects.filter(school=school).values_list("code", flat=True))
    n = len(taken) + 1
    while f"EMP-{n:04d}" in taken:
        n += 1
    employee = Employee.objects.create(school=school, code=f"EMP-{n:04d}", **data)
    name_logins([employee])
    if username:
        _make_login(user, employee, username, password, password_hash)
    return employee


@transaction.atomic
def update_employee(user, employee, **data):
    """employee must already be known to belong to the user's school. A new salary also changes the drafts they are in.
    Becoming a finance officer, or no longer being one, changes what their log in opens."""
    _lock_school(user.school_id)
    old = Employee.objects.get(pk=employee.pk)
    officer = data.get("position", old.position) == roles.FINANCE_OFFICER
    moved = officer != (old.position == roles.FINANCE_OFFICER)
    if moved:
        _only_admin(user)
    update_contact(employee, **data)
    name_logins([employee])
    if moved and employee.user:  # only a finance officer can be suspended, so nobody else may stay so
        change = {"role": roles.FINANCE_OFFICER} if officer else {"role": roles.EMPLOYEE, "status": User.Status.ACTIVE}
        account_services.update_user_in_own_school(actor=user, user=employee.user, data=change)
    if employee.monthly_salary != old.monthly_salary:
        record_event(user, f"{user.name} changed the salary of {employee.name}", user.school)  # no amounts: LETS sees these entries too
    if (employee.monthly_salary, employee.minimum_wage) != (old.monthly_salary, old.minimum_wage):
        _recompute_open(user.school_id, employee=employee)
    return employee


@transaction.atomic
@transaction.atomic
def import_employees(user, rows):
    """All or nothing. Someone already on file is found by name and updated; an empty optional box keeps what is on file.
    Nobody is removed and no log in is made. A finance officer is added or changed one at a time, where their log in is."""
    _lock_school(user.school_id)  # no one can add the same name meanwhile
    on_file = defaultdict(list)
    for e in Employee.objects.filter(school_id=user.school_id).select_related("user"):
        on_file[" ".join(e.name.lower().split())].append(e)
    listed, new, known, problems = set(), [], [], []
    for n, row in enumerate(rows):
        key = " ".join(row["name"].lower().split())
        matches = on_file[key]
        active = [e for e in matches if not e.removed_at]
        officer = row["position"] == roles.FINANCE_OFFICER
        if key in listed:
            problem = f"{row['name']} is in the list twice."
        elif len(active) > 1:
            problem = f"{len(active)} employees are named {row['name']}. Edit them one by one."
        elif matches and not active:
            problem = f"{row['name']} is inactive. Make them active first, or take them out of the list."
        elif officer != bool(active and _is_officer(active[0])):
            problem = f"{row['name']}: add or change a finance officer on the Employees page, not by upload."
        else:
            problem = ""
        listed.add(key)
        if problem:
            problems.append((n, problem))
        elif active:
            known.append((active[0], {k: v for k, v in row.items() if v != ""}))
        else:
            new.append(row)
    if problems:
        raise ListRefused(problems)
    for row in new:
        create_employee(user, **row)
    for employee, data in known:
        update_employee(user, employee, **data)
    record_event(user, f"{user.name} uploaded an employee list: {len(new)} added, {len(known)} updated", user.school)
    return {"added": len(new), "updated": len(known)}


def _make_login(user, employee, username, password, password_hash=""):
    employee.user = account_services.create_school_user(
        actor=user, name=employee.name, email=username, password=password, password_hash=password_hash, school=user.school,
        role=roles.FINANCE_OFFICER if _is_officer(employee) else roles.EMPLOYEE)
    employee.save(update_fields=["user"])


@transaction.atomic
def give_login(user, employee, *, username, password):
    """Makes the log in of an employee, or changes the username and password of the one they have.
    employee must already be known to belong to the user's school."""
    _lock_school(user.school_id)  # two people cannot each make one
    employee = Employee.objects.get(pk=employee.pk)
    if _is_officer(employee):
        _only_admin(user)
    if not employee.user_id:
        return _make_login(user, employee, username, password)
    if username != employee.user.email:
        account_services.update_user_in_own_school(actor=user, user=employee.user, data={"email": username})
    account_services.reset_user_password(actor=user, user=employee.user, password=password)


@transaction.atomic
def remove_employee(user, employee):
    """Their log in is deleted, or suspended when receipts and other records carry its name. Someone with a payslip or
    such a log in is only taken off the lists; anyone else is deleted. Returns True when the record was kept.
    employee must already be known to belong to the user's school."""
    _lock_school(user.school_id)  # no payslip can be added meanwhile
    employee = Employee.objects.get(pk=employee.pk)
    if _is_officer(employee):
        _only_admin(user)
    kept, login, name = employee.payslips.exists(), employee.user, employee.name
    if login:
        try:
            with transaction.atomic():
                login.delete()
            employee.user = None
        except ProtectedError:
            kept = True
            account_services.update_user_in_own_school(actor=user, user=login, data={"status": User.Status.SUSPENDED})
            account_services.revoke_all_sessions(login)
    if kept:
        employee.removed_at = timezone.now()
        employee.save(update_fields=["user", "removed_at"])
    else:
        employee.delete()
    record_event(user, f"{user.name} removed {name} from the employees", user.school)
    return kept


@transaction.atomic
def restore_employee(user, employee):
    """A log in that was only suspended works again. employee must already be known to belong to the user's school."""
    if _is_officer(employee):
        _only_admin(user)
    if employee.user:
        account_services.update_user_in_own_school(actor=user, user=employee.user, data={"status": User.Status.ACTIVE})
    employee.removed_at = None
    employee.save(update_fields=["removed_at"])
    record_event(user, f"{user.name} brought back {employee.name} to the employees", user.school)
    return employee


# ---------- employees who register themselves ----------
@transaction.atomic
def submit_registration(school, data):
    """From the public form. The school is the one in the link."""
    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limit below holds
    waiting = EmployeeRegistration.objects.filter(school=school)
    if not school.accounting_forms_open:
        raise RuleBroken("Employee registration is closed. Contact the school.")
    if waiting.count() >= MAX_PENDING:
        raise RuleBroken("The school cannot take more online registrations right now. Contact the school.")
    number = new_transaction_no()
    while waiting.filter(number=number).exists():
        number = new_transaction_no()
    return EmployeeRegistration.objects.create(school=school, number=number, **{**data, "password": make_password(data["password"])})


def _lock_registration(school_id, pk):
    _lock_school(school_id)
    registration = EmployeeRegistration.objects.filter(school_id=school_id, pk=pk).first()
    if registration is None:
        raise RuleBroken("Someone else already checked this registration.")
    return registration


@transaction.atomic
def approve_registration(user, pk, **data):
    """data is the registration as the office corrected it, with the salary the office typed. A password typed here
    replaces the one they chose on the form."""
    registration = _lock_registration(user.school_id, pk)
    if data.get("username"):
        data["password_hash"] = registration.password
    employee = create_employee(user, **data, consent_name=registration.consent_name, consent_at=registration.created_at)
    registration.delete()
    return employee


@transaction.atomic
def remove_registration(user, pk):
    registration = _lock_registration(user.school_id, pk)
    record_event(user, f"{user.name} removed the employee registration of {registration.name}", user.school)
    registration.delete()


# ---------- payroll ----------
OPEN = (Payroll.Status.DRAFT, Payroll.Status.WAITING)  # not yet approved, so its amounts still follow the salaries


def _compute(slip):
    """Fills in everything the office does not type."""
    part, days = slip.payroll.part, slip.payroll.work_days
    slip.basic = rates.share(slip.monthly_salary, part)
    slip.absences = min(rates.absence_cut(slip.monthly_salary, days, slip.absent_days), slip.basic)  # some cut-offs have more work days than others
    slip.overtime = rates.overtime_pay(slip.monthly_salary, days, slip.overtime_hours)
    for field, amount in rates.contributions(slip.monthly_salary).items():
        setattr(slip, field, rates.share(amount, part))
    slip.gross = slip.basic - slip.absences + slip.overtime
    if slip.gross > LIMIT:
        raise RuleBroken("The pay must be below 10 billion.")
    taxable = slip.gross - slip.sss - slip.philhealth - slip.pagibig
    slip.tax = rates.ZERO if slip.minimum_wage else rates.withholding_tax(taxable, part)
    slip.net = taxable - slip.tax
    return slip


def _recompute_open(school_id, *, employee=None):
    """After a salary or the work days have changed. The caller holds the school lock."""
    slips = Payslip.objects.filter(payroll__school_id=school_id, payroll__status__in=OPEN).select_related("payroll", "employee")
    if employee:
        slips = slips.filter(employee=employee)
    touched = {}
    for slip in slips:
        slip.monthly_salary, slip.minimum_wage = slip.employee.monthly_salary, slip.employee.minimum_wage
        _compute(slip).save()
        touched[slip.payroll_id] = slip.payroll
    for payroll in touched.values():  # what the admin has open is no longer what they would approve
        payroll.save(update_fields=["updated_at"])


@transaction.atomic
def set_work_days(user, work_days):
    """The daily rate of the school. Approved payrolls keep the one they were made with."""
    _lock_school(user.school_id)
    school = School.objects.get(pk=user.school_id)
    if school.payroll_days == work_days:
        return school
    school.payroll_days = work_days
    school.save(update_fields=["payroll_days"])
    Payroll.objects.filter(school=school, status__in=OPEN).update(work_days=work_days)
    _recompute_open(school.pk)
    record_event(user, f"{user.name} set the payroll work days to {work_days} a year", school)
    return school


def _period(month, part):
    last = date(month.year, month.month, monthrange(month.year, month.month)[1])
    return (month.replace(day=16 if part == Payroll.Part.SECOND else 1), month.replace(day=15) if part == Payroll.Part.FIRST else last)


def _lock_payroll(payroll, status):
    _lock_school(payroll.school_id)
    payroll = Payroll.objects.get(pk=payroll.pk)
    if payroll.status != status:
        raise RuleBroken({
            Payroll.Status.DRAFT: "This payroll is not sent for approval yet." if status == Payroll.Status.WAITING else "Only an approved payroll can be voided.",
            Payroll.Status.WAITING: "This payroll waits for approval. The accounting admin must return it before it can change." if status == Payroll.Status.DRAFT else "Only an approved payroll can be voided.",
            Payroll.Status.FINAL: "This payroll is already approved.",
            Payroll.Status.VOID: "This payroll is already void.",
        }[payroll.status])
    return payroll


@transaction.atomic
def create_payroll(user, *, month, part, pay_date):
    """A draft for every employee who is not yet in a payroll that covers any of these days."""
    start, end = _period(month, part)
    number = next_number(Payroll, user.school_id)  # locks the school, so two people cannot both add the same employee
    paid = Payslip.objects.filter(payroll__school_id=user.school_id, payroll__start__lte=end, payroll__end__gte=start).exclude(payroll__status=Payroll.Status.VOID)
    employees = selectors.employees_of(user.school_id)
    if not employees.exists():
        raise RuleBroken("Add your employees first.")
    employees = list(employees.exclude(pk__in=paid.values("employee")))
    if not employees:
        raise RuleBroken("Every employee is already in a payroll for these dates.")
    payroll = Payroll.objects.create(school_id=user.school_id, number=number, part=part, start=start, end=end, pay_date=pay_date, created_by=user,
                                     work_days=School.objects.values_list("payroll_days", flat=True).get(pk=user.school_id))
    for e in employees:
        _compute(Payslip(payroll=payroll, employee=e, monthly_salary=e.monthly_salary, minimum_wage=e.minimum_wage)).save()
    return payroll


@transaction.atomic
def set_hours(payroll, rows):
    """rows is [{id, overtime_hours, absent_days}]: all or nothing. A payslip left out stays as it is."""
    payroll = _lock_payroll(payroll, Payroll.Status.DRAFT)
    slips = {s.pk: s for s in payroll.payslips.select_related("employee")}
    if any(row["id"] not in slips for row in rows):
        raise RuleBroken("Someone in this list is no longer in the payroll. Open the payroll again.")
    for row in rows:
        slip = slips[row["id"]]
        slip.payroll, slip.overtime_hours, slip.absent_days = payroll, row["overtime_hours"], row["absent_days"]
        _compute(slip).save()
    payroll.save(update_fields=["updated_at"])
    return payroll


def _check_pay(slips):
    if short := [s.employee.name for s in slips if s.net < 0]:
        raise RuleBroken(f"The deductions are more than the pay for {'; '.join(short[:3])}. Change their hours or take them out first.")


@transaction.atomic
def send_payroll(user, payroll):
    """To the accounting admin. Nobody changes the hours until it is returned."""
    payroll = _lock_payroll(payroll, Payroll.Status.DRAFT)
    _check_pay(payroll.payslips.select_related("employee"))
    payroll.status, payroll.return_reason = Payroll.Status.WAITING, ""
    payroll.save()
    record_event(user, f"Payroll PR-{payroll.number:04d} was sent for approval by {user.name}", user.school)
    return payroll


@transaction.atomic
def return_payroll(user, payroll, *, reason):
    payroll = _lock_payroll(payroll, Payroll.Status.WAITING)
    payroll.status, payroll.return_reason = Payroll.Status.DRAFT, reason
    payroll.save()
    record_event(user, f"Payroll PR-{payroll.number:04d} was returned for correction by {user.name}", user.school)
    return payroll


@transaction.atomic
def remove_payslip(slip):
    """Takes the employee out of a draft."""
    payroll = _lock_payroll(slip.payroll, Payroll.Status.DRAFT)
    if payroll.payslips.count() == 1:
        raise RuleBroken("This is the only employee in the payroll. Delete the draft instead.")
    slip.delete()
    payroll.save(update_fields=["updated_at"])


@transaction.atomic
def delete_draft(user, payroll):
    payroll = _lock_payroll(payroll, Payroll.Status.DRAFT)
    record_event(user, f"{user.name} deleted the draft payroll {payroll.start:%b %d} to {payroll.end:%b %d, %Y}", user.school)
    payroll.delete()


@transaction.atomic
def finalize_payroll(user, payroll, *, seen, paid_with=""):
    """seen is the updated_at of the payroll on the admin's screen: what they approve is what they looked at.
    Records two expenses: the take-home pay, and what goes to the government, which is paid later on the Expenses page."""
    payroll = _lock_payroll(payroll, Payroll.Status.WAITING)
    if payroll.updated_at != seen:
        raise RuleBroken("This payroll was changed while you had it open. Close this window and check it again.")
    slips = list(payroll.payslips.select_related("employee"))
    _check_pay(slips)
    net, government = sum(s.net for s in slips), sum(r["total"] for r in selectors.government_shares(slips))
    if max(net, government) > LIMIT:
        raise RuleBroken("The payroll total must be below 10 billion.")
    period = f"{payroll.start:%b %d} to {payroll.end:%b %d, %Y}"
    if net:
        payroll.salaries = create_expense(user, paid_with=paid_with, category=Expense.Category.SALARIES, description=f"Payroll PR-{payroll.number:04d}, {period}",
                                          bill_date=payroll.pay_date, due_date=payroll.pay_date, amount=net)
    # The agencies have different deadlines in the next month. The 10th is the earliest of them.
    due = (payroll.end.replace(day=28) + timedelta(days=4)).replace(day=10)
    payroll.government = create_expense(user, category=Expense.Category.TAXES, description=f"SSS, PhilHealth, Pag-IBIG and tax for payroll PR-{payroll.number:04d}, {period}",
                                        bill_date=payroll.pay_date, due_date=max(due, payroll.pay_date), amount=government)
    payroll.status, payroll.finalized_by, payroll.finalized_at = Payroll.Status.FINAL, user, timezone.now()
    payroll.save()
    record_event(user, f"Payroll PR-{payroll.number:04d} was approved by {user.name}", user.school)
    return payroll


@transaction.atomic
def void_payroll(user, payroll):
    """Its two expenses and their payments become void with it, and employees no longer see its payslips."""
    payroll = _lock_payroll(payroll, Payroll.Status.FINAL)
    expenses = [pk for pk in (payroll.salaries_id, payroll.government_id) if pk]
    list(Expense.objects.select_for_update().filter(pk__in=expenses).order_by("pk"))  # no payment can be added meanwhile
    ExpensePayment.objects.filter(expense__in=expenses).update(voided=True)
    Expense.objects.filter(pk__in=expenses).update(voided=True)
    payroll.status = Payroll.Status.VOID
    payroll.save()
    record_event(user, f"Payroll PR-{payroll.number:04d} was voided by {user.name}", user.school)
