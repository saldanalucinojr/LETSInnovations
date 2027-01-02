from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import ProtectedError, Sum
from django.utils import timezone

from accounting.models import Expense, ExpensePayment
from accounting.services import LIMIT, ListRefused, RuleBroken, name_logins, next_number, create_expense, update_contact, warn_of_namesake
from accounts import roles, services as account_services
from accounts.models import User
from accounts.services import record_event
from enrollment.services import MAX_PENDING, new_transaction_no
from schools.models import School

from . import rates, selectors
from .models import Deduction, Employee, EmployeeRegistration, Payroll, PayrollRates, Payslip, PayslipDeduction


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
        _recompute_drafts(user.school_id, employee=employee, salary=True)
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
def _owed(deductions):
    """{deduction id: (scheduled, taken)} over approved payrolls."""
    rows = (PayslipDeduction.objects.filter(deduction__in=deductions, payslip__payroll__status=Payroll.Status.FINAL)
            .values("deduction").annotate(due=Sum("scheduled"), taken=Sum("amount")))
    return {r["deduction"]: (r["due"], r["taken"]) for r in rows}


def _lines(slip, available):
    """The repeating deductions of this payslip. Each takes only what is left of the pay; the rest stays owed."""
    part = slip.payroll.part
    mine = list(Deduction.objects.filter(employee_id=slip.employee_id))
    history, lines = _owed(mine), []
    for d in mine:
        due, taken = history.get(d.pk, (rates.ZERO, rates.ZERO))
        if part == "Whole month":
            share = d.amount
        elif d.schedule == Deduction.Schedule.SPLIT:
            share = rates.share(d.amount, part)
        else:
            share = d.amount if d.schedule == part else rates.ZERO
        wanted = share + max(due - taken, rates.ZERO)  # with what earlier payrolls could not take
        if d.total is not None:
            wanted = min(wanted, max(d.total - taken, rates.ZERO))
            share = min(share, wanted)
        if not wanted:
            continue
        amount = min(wanted, max(available, rates.ZERO))
        available -= amount
        lines.append(PayslipDeduction(deduction=d, name=d.name, scheduled=share, amount=amount, balance=None if d.total is None else d.total - taken - amount))
    return lines


def _compute(slip, table=None):
    """Fills in everything the office does not type. slip.new_lines is saved by _save."""
    table = table or selectors.rates_of(slip.payroll.school_id)
    part = slip.payroll.part
    slip.basic = rates.share(slip.monthly_salary, part)
    if slip.absences > slip.basic:
        raise RuleBroken(f"The absences of {slip.employee.name} are more than the salary for this period.")
    for field, amount in rates.contributions(slip.monthly_salary, table).items():
        setattr(slip, field, rates.share(amount, part))
    for field in ("sss", "philhealth", "pagibig"):
        if (typed := getattr(slip, f"{field}_override")) is not None:
            setattr(slip, field, typed)
    slip.gross = slip.basic - slip.absences + slip.overtime + slip.allowance
    if slip.gross > LIMIT:
        raise RuleBroken("The pay must be below 10 billion.")
    taxable = slip.gross - slip.allowance - slip.sss - slip.philhealth - slip.pagibig
    slip.tax = rates.ZERO if slip.minimum_wage else rates.withholding_tax(taxable, part, table)
    if slip.tax_override is not None:
        slip.tax = slip.tax_override
    left = slip.gross - slip.sss - slip.philhealth - slip.pagibig - slip.tax - slip.loans - slip.other_deductions
    slip.new_lines = _lines(slip, left)
    slip.net = left - sum(line.amount for line in slip.new_lines)
    return slip


def _save(slip):
    slip.save()
    slip.lines.all().delete()
    for line in slip.new_lines:
        line.payslip = slip
    PayslipDeduction.objects.bulk_create(slip.new_lines)


def _recompute_drafts(school_id, *, employee=None, salary=False):
    """After something a draft is made from has changed. The caller holds the school lock."""
    slips = Payslip.objects.filter(payroll__school_id=school_id, payroll__status=Payroll.Status.DRAFT).select_related("payroll", "employee")
    if employee:
        slips = slips.filter(employee=employee)
    table, touched = selectors.rates_of(school_id), {}
    for slip in slips:
        if salary:
            slip.monthly_salary, slip.minimum_wage = slip.employee.monthly_salary, slip.employee.minimum_wage
        _save(_compute(slip, table))
        touched[slip.payroll_id] = slip.payroll
    for payroll in touched.values():  # what the admin has open is no longer what they would approve
        payroll.save(update_fields=["updated_at"])


# ---------- repeating deductions and rates ----------
@transaction.atomic
def save_deduction(user, employee, deduction=None, **data):
    """employee and deduction must already be known to belong to the user's school."""
    _lock_school(user.school_id)
    deduction = deduction or Deduction(school_id=user.school_id, employee=employee)
    for field, value in data.items():
        setattr(deduction, field, value)
    deduction.save()
    record_event(user, f"{user.name} saved the {deduction.name} deduction of {employee.name}", user.school)  # no amounts: LETS sees these entries too
    _recompute_drafts(user.school_id, employee=employee)
    return deduction


@transaction.atomic
def delete_deduction(user, deduction):
    """Stops it. Payslips already approved keep their line."""
    _lock_school(user.school_id)
    employee = deduction.employee
    record_event(user, f"{user.name} stopped the {deduction.name} deduction of {employee.name}", user.school)
    deduction.delete()
    _recompute_drafts(user.school_id, employee=employee)


@transaction.atomic
def set_rates(user, data):
    """data=None goes back to the official rates. Only drafts and later payrolls change."""
    _lock_school(user.school_id)
    if data is None:
        PayrollRates.objects.filter(school_id=user.school_id).delete()
        record_event(user, f"{user.name} went back to the official payroll rates", user.school)
    else:
        PayrollRates.objects.update_or_create(school_id=user.school_id, defaults={"data": data})
        record_event(user, f"{user.name} changed the payroll rates", user.school)
    _recompute_drafts(user.school_id)


def _period(month, part):
    last = date(month.year, month.month, monthrange(month.year, month.month)[1])
    return (month.replace(day=16 if part == Payroll.Part.SECOND else 1), month.replace(day=15) if part == Payroll.Part.FIRST else last)


def _lock_payroll(payroll, status):
    _lock_school(payroll.school_id)
    payroll = Payroll.objects.get(pk=payroll.pk)
    if payroll.status != status:
        raise RuleBroken({Payroll.Status.DRAFT: "This payroll is already approved.", Payroll.Status.FINAL: "Only an approved payroll can be voided."}[status]
                         if payroll.status != Payroll.Status.VOID else "This payroll is already void.")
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
    payroll = Payroll.objects.create(school_id=user.school_id, number=number, part=part, start=start, end=end, pay_date=pay_date, created_by=user)
    table = selectors.rates_of(user.school_id)
    for e in employees:
        _save(_compute(Payslip(payroll=payroll, employee=e, monthly_salary=e.monthly_salary, minimum_wage=e.minimum_wage), table))
    return payroll


@transaction.atomic
def update_payslip(slip, **data):
    """slip must already be known to belong to the user's school."""
    payroll = _lock_payroll(slip.payroll, Payroll.Status.DRAFT)
    slip = Payslip.objects.select_related("employee").get(pk=slip.pk)
    slip.payroll = payroll
    for field, value in data.items():
        setattr(slip, field, value)
    if _compute(slip).net < 0:
        raise RuleBroken(f"The deductions are more than the pay by {-slip.net:,.2f}.")
    _save(slip)
    payroll.save(update_fields=["updated_at"])
    return slip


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
    payroll = _lock_payroll(payroll, Payroll.Status.DRAFT)
    if payroll.updated_at != seen:
        raise RuleBroken("This payroll was changed while you had it open. Close this window and check it again.")
    slips = list(payroll.payslips.select_related("employee"))
    if short := [s.employee.name for s in slips if s.net < 0]:
        raise RuleBroken(f"The deductions are more than the pay for {'; '.join(short[:3])}. Edit or take them out first.")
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
    _recompute_drafts(user.school_id)  # another draft may not take what this one just did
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
    _recompute_drafts(user.school_id)  # what it took is owed again
