import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from itertools import count

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import F, Max, Q, Sum
from django.utils import timezone

from accounts import roles, services as account_services
from accounts.models import User
from accounts.services import record_event
from enrollment.models import NO_LRN_GRADES
from enrollment.selectors import is_open
from enrollment.services import MAX_PENDING, new_transaction_no
from schools.models import School

from .models import Customer, Expense, ExpensePayment, Invoice, InvoiceLine, Receipt, ReceiptLine, Registration, Supplier, Supply

LIMIT = Decimal("9999999999.99")
MAX_STOCK = 1_000_000


class RuleBroken(Exception):
    """A business rule refused the change; the message is shown to the user."""


class LooksDuplicate(RuleBroken):
    """Only a warning: it may be on file already. The user can check and save it anyway."""


def _same_name(name):
    return " ".join(name.lower().split())


def warn_of_namesake(on_file, name, what):
    """on_file: the records of this kind in the user's school. Two people can share a name, so this is never a hard rule."""
    for other in on_file:
        if _same_name(other.name) == _same_name(name):
            code, removed = getattr(other, "code", ""), getattr(other, "removed_at", None)
            raise LooksDuplicate(f"{what} named {other.name} is already on file{f' as {code}' if code else ''}{', but not active' if removed else ''}. "
                                 "Check the list first. Add this one only if it is another one.")


def _warn_of_same_bill(school_id, supplier=None, reference="", **data):
    """The same supplier, or the same description when there is no supplier, with the same bill number, or the same
    amount and date. Two different bill numbers are two bills."""
    bills = Expense.objects.filter(school_id=school_id, voided=False, supplier=supplier)
    if supplier is None:
        bills = bills.filter(description__iexact=data["description"])
    same_day = Q(amount=data["amount"], bill_date=data["bill_date"])
    same = bills.filter(Q(reference__iexact=reference) | same_day & Q(reference="") if reference else same_day).order_by("-id").first()
    if same:
        raise LooksDuplicate(f"This looks like E-{same.number:06d}, {same.description}, {same.amount:,.2f}, dated {same.bill_date:%b} {same.bill_date.day}, {same.bill_date.year}. "
                             "Check it first, so the same bill is not paid twice. Save this one only if it is another bill.")


def is_lrn(code):
    return bool(re.fullmatch(r"[0-9]{12}", code))


def _code_for(school_id, kind, grade, code, current=None):
    """The LRN or ID number to save. Anyone without one gets the next free number; a student may lack an LRN only in
    kindergarten. current is the record being edited: it keeps its number when no other is typed."""
    School.objects.select_for_update().get(pk=school_id)  # two people cannot take the same one
    others = Customer.objects.filter(school_id=school_id).exclude(pk=current.pk if current else None)
    if not code and current and not is_lrn(current.code):
        code = current.code
    without_lrn = grade in NO_LRN_GRADES and code in ("", current.code if current else "")
    if kind == Customer.Kind.STUDENT and not (is_lrn(code) or without_lrn):
        raise RuleBroken("Enter the student's LRN. It has 12 digits.")
    if code:
        if taken := others.filter(code__iexact=code).first():
            raise RuleBroken(_taken(code, taken))
        return code
    return next(_free_ids({c.lower() for c in others.values_list("code", flat=True)}))


def _taken(code, owner):
    if owner.removed_at:
        return f"{code} belongs to {owner.name}, who was removed. On the Students page, set Show to Removed and bring them back."
    return f"{code} already belongs to {owner.name}."


def _free_ids(taken):
    """C-000001, C-000002 and so on, starting after as many as are taken (lower case) and skipping those."""
    return (code for n in count(len(taken) + 1) if (code := f"C-{n:06d}").lower() not in taken)


def _for_kind(kind, data):
    """A student needs a grade level. Nobody else keeps a grade level, a section or a guardian."""
    if kind != Customer.Kind.STUDENT:
        return {**data, "grade": "", "section": "", "guardian_name": ""}
    if not data.get("grade"):
        raise RuleBroken("Choose the student's grade level.")
    return data


@transaction.atomic
def create_customer(school, *, kind=Customer.Kind.CUSTOMER, code="", warn=False, actor=None, username="", password="", password_hash="", **data):
    """warn: raise LooksDuplicate when the name is already on file. username and password make their log in. password_hash is
    the one they chose on the online form."""
    if bool(username) != bool(password or password_hash):
        raise RuleBroken("Type both the username and the password, or leave both blank.")
    data = _for_kind(kind, data)
    code = _code_for(school.pk, kind, data["grade"], code)
    if warn:
        warn_of_namesake(Customer.objects.filter(school=school), data["name"], "Someone")
    customer = Customer.objects.create(school=school, kind=kind, code=code, **data)
    if username:
        _make_login(actor, customer, username=username, password=password, password_hash=password_hash)
    return customer


def _make_login(actor, customer, **login):
    customer.user = account_services.create_school_user(
        actor=actor, name=customer.name, email=login.pop("username"), school=customer.school, role=roles.PAYER, **login)
    customer.save(update_fields=["user"])


@transaction.atomic
def update_customer(customer, **data):
    kind = data.get("kind", customer.kind)
    data = _for_kind(kind, {"grade": customer.grade, **data})
    data["code"] = _code_for(customer.school_id, kind, data["grade"], data.get("code", customer.code), customer)
    update_contact(customer, **data)
    name_logins([customer])
    return customer


def name_logins(customers):
    """A log in shows the name on file."""
    names = {c.user_id: c.name for c in customers if c.user_id}
    users = [u for u in User.objects.filter(pk__in=names) if u.name != names[u.pk]]
    for u in users:
        u.name = names[u.pk]
    User.objects.bulk_update(users, ["name"], batch_size=500)


@transaction.atomic
def give_login(user, customer, *, username, password):
    """Makes the log in of a student or other payer, or changes the username and password of the one they have.
    customer must already be known to belong to the user's client."""
    customer = Customer.objects.select_for_update().get(pk=customer.pk)  # two people cannot each make one
    if not customer.user_id:
        return _make_login(user, customer, username=username, password=password)
    if username != customer.user.email:
        account_services.update_user_in_own_school(actor=user, user=customer.user, data={"email": username})
    account_services.reset_user_password(actor=user, user=customer.user, password=password)


@transaction.atomic
def remove_customer(user, customer):
    """Their log in is deleted either way. Someone with a bill or a payment, void ones too, is only taken off the lists,
    so those records keep their name; anyone else is deleted. Returns True when the record was kept.
    customer must already be known to belong to the user's client."""
    customer = Customer.objects.select_for_update().get(pk=customer.pk)  # no bill or payment can be added meanwhile
    kept, login, name = customer.invoices.exists() or Receipt.objects.filter(customer=customer).exists(), customer.user, customer.name
    if kept:
        customer.user, customer.removed_at = None, timezone.now()
        customer.save(update_fields=["user", "removed_at"])
    else:
        customer.delete()
    if login:
        login.delete()
    record_event(user, f"{user.name} removed {name} from the students and other payers", user.school)
    return kept


@transaction.atomic
def restore_customer(user, customer):
    """customer must already be known to belong to the user's client. The office gives them a new log in if they need one."""
    customer.removed_at = None
    customer.save(update_fields=["removed_at"])
    record_event(user, f"{user.name} brought back {customer.name} to the students and other payers", user.school)
    return customer


@transaction.atomic
def submit_registration(school, data):
    """From the public form. The school is the one in the link. It is not told whether the LRN is already on file."""
    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limit below holds
    waiting = Registration.objects.filter(school=school)
    if not is_open(school):
        raise RuleBroken("Online registration is closed. Contact the school.")
    if waiting.count() >= MAX_PENDING:
        raise RuleBroken("The school cannot take more online registrations right now. Contact the school.")
    number = new_transaction_no()
    while waiting.filter(number=number).exists():
        number = new_transaction_no()
    return Registration.objects.create(school=school, number=number, **{**data, "password": make_password(data["password"])})


def _lock_registration(school_id, pk):
    registration = Registration.objects.select_for_update().filter(school_id=school_id, pk=pk).first()
    if registration is None:
        raise RuleBroken("Someone else already checked this registration.")
    return registration


@transaction.atomic
def approve_registration(user, pk, *, update, code="", username="", password="", **data):
    """data is the registration as the office corrected it. They log in with what they chose on the form, unless the office
    typed another password. A student on file who has a log in keeps that one. A student on file with the same LRN is changed only when
    update says so, and what the form left empty stays as it was."""
    registration = _lock_registration(user.school_id, pk)
    chosen = registration.password if username else ""
    if bool(username) != bool(password or chosen):
        raise RuleBroken("Type both the username and the password, or leave both blank.")
    consent = {"consent_name": registration.consent_name, "consent_at": registration.created_at}
    data["kind"] = Customer.Kind.STUDENT
    student = Customer.objects.filter(school_id=user.school_id, kind=Customer.Kind.STUDENT, code=code, removed_at=None).first() if update and code else None
    if student:
        update_customer(student, code=code, **{k: v for k, v in data.items() if v or k == "middle_name"}, **consent)
        if username and not student.user_id:
            _make_login(user, student, username=username, password=password, password_hash=chosen)
    else:
        student = create_customer(user.school, code=code, actor=user, username=username, password=password, password_hash=chosen, **data, **consent)
    registration.delete()
    return student


@transaction.atomic
def remove_registration(user, pk):
    registration = _lock_registration(user.school_id, pk)
    record_event(user, f"{user.name} removed the online registration of {registration.name}", user.school)
    registration.delete()


class ListRefused(Exception):
    """problems: [(position in the list, counted from 0; what is wrong with it)]."""

    def __init__(self, problems):
        self.problems = problems


@transaction.atomic
def import_students(user, rows):
    """All or nothing. A student already on file is found by LRN, or by name while they have no LRN yet, and is updated.
    An empty guardian or phone keeps what is on file. Students who are not in the list are left alone."""
    School.objects.select_for_update().get(pk=user.school_id)  # no one can take the same LRN meanwhile
    on_file = list(Customer.objects.filter(school_id=user.school_id))
    by_code, by_name = {c.code.lower(): c for c in on_file}, defaultdict(list)
    for c in on_file:
        if c.kind == Customer.Kind.STUDENT and not c.removed_at:
            by_name[_same_name(c.name)].append(c)
    free_ids, listed, new, known, problems = _free_ids(set(by_code)), set(), [], [], []
    found = set()

    def match(row):
        """The student on file this row is about, or None for a new one."""
        lrn, namesakes = row["code"], by_name[_same_name(row["name"])]
        if not lrn and row["grade"] not in NO_LRN_GRADES:
            raise RuleBroken("Enter the LRN. Only K-1 and K-2 may leave it empty.")
        key = lrn or _same_name(row["name"])
        if key in listed:
            raise RuleBroken(f"{lrn or row['name']} is in the list twice.")
        listed.add(key)
        if owner := by_code.get(lrn):
            if owner.removed_at:
                raise RuleBroken(_taken(lrn, owner))
            if owner.kind != Customer.Kind.STUDENT:
                raise RuleBroken(f"{lrn} already belongs to {owner.name}, who is not a student.")
            return owner
        waiting = [c for c in namesakes if not is_lrn(c.code)]
        if len(waiting) > 1:
            raise RuleBroken(f"{len(waiting)} students without an LRN are named {row['name']}. Edit them one by one.")
        if not lrn and not waiting and namesakes:
            raise RuleBroken(f"{row['name']} is already on file with LRN {namesakes[0].code}. Put that LRN in the list.")
        return waiting[0] if waiting else None

    for n, row in enumerate(rows):
        try:
            student = match(row)
            if student and student.pk in found:
                raise RuleBroken(f"{row['name']} is in the list twice.")
        except RuleBroken as e:
            problems.append((n, str(e)))
            continue
        if student:
            known.append(student)
            found.add(student.pk)
        else:
            student = Customer(school_id=user.school_id, kind=Customer.Kind.STUDENT, code=next(free_ids) if not row["code"] else "")
            new.append(student)
        student.name, student.grade, student.section = row["name"], row["grade"], row["section"]
        student.first_name, student.middle_name, student.last_name = row["first_name"], row["middle_name"], row["last_name"]
        student.code = row["code"] or student.code
        student.guardian_name = row["guardian_name"] or student.guardian_name
        student.phone = row["phone"] or student.phone
    if problems:
        raise ListRefused(problems)
    Customer.objects.bulk_create(new, batch_size=500)
    Customer.objects.bulk_update(known, ["name", "first_name", "middle_name", "last_name", "code", "grade", "section", "guardian_name", "phone"], batch_size=500)
    name_logins(known)
    record_event(user, f"{user.name} uploaded a student list: {len(new)} added, {len(known)} updated", user.school)
    return {"added": len(new), "updated": len(known)}


def create_supplier(school, *, warn=False, **data):
    if warn:
        warn_of_namesake(Supplier.objects.filter(school=school), data["name"], "A supplier")
    return Supplier.objects.create(school=school, **data)


def _free_supply_name(school_id, name, current=None):
    School.objects.select_for_update().get(pk=school_id)  # two people cannot add the same one
    if Supply.objects.filter(school_id=school_id, name__iexact=name).exclude(pk=current).exists():
        raise RuleBroken(f"{name} is already on your list.")


@transaction.atomic
def create_supply(user, *, name, price, quantity=0):
    _free_supply_name(user.school_id, name)
    supply = Supply.objects.create(school_id=user.school_id, name=name, price=price, quantity=quantity)
    record_event(user, f"{user.name} added {name} to the supplies, {quantity:,} in stock", user.school)
    return supply


@transaction.atomic
def update_supply(user, supply, **data):
    """The name and the price. The stock changes only by change_stock, so a sale made meanwhile is never overwritten.
    supply must already be known to belong to the user's client."""
    if "name" in data:
        _free_supply_name(user.school_id, data["name"], supply.pk)
    old = supply.price
    for field, value in data.items():
        setattr(supply, field, value)
    if data:
        supply.save(update_fields=list(data))
    if supply.price != old:
        record_event(user, f"{user.name} changed the price of {supply.name} from {old:,.2f} to {supply.price:,.2f}", user.school)
    return supply


@transaction.atomic
def change_stock(user, supply, *, change, reason=""):
    """change is how many were added, or taken out when below zero. supply must already belong to the user's client."""
    School.objects.select_for_update().get(pk=user.school_id)  # before the stock, as in record_receipt
    supply = Supply.objects.select_for_update().filter(pk=supply.pk).first()
    if supply is None:
        raise RuleBroken("Someone else removed this from the supplies.")
    if change < 0 and not reason:
        raise RuleBroken("Enter why you take them out.")
    if supply.quantity + change < 0:
        raise RuleBroken(f"Only {supply.quantity:,} left.")
    if supply.quantity + change > MAX_STOCK:
        raise RuleBroken(f"The stock can be up to {MAX_STOCK:,}.")
    supply.quantity += change
    supply.save(update_fields=["quantity"])
    what = f"added {change:,}" if change > 0 else f"took out {-change:,}"
    record_event(user, f"{user.name} {what} {supply.name}{f' ({reason})' if reason else ''}, {supply.quantity:,} now in stock", user.school)
    return supply


@transaction.atomic
def remove_supply(user, supply):
    """Receipts keep the name and the amount of what was sold. supply must already belong to the user's client."""
    record_event(user, f"{user.name} removed {supply.name} from the supplies", user.school)
    supply.delete()


def _take_from_stock(school_id, lines):
    """Checks the lines that sell a supply, takes them off the stock and names them. The amount was worked out on the
    counter's screen, so a price changed meanwhile is refused: the payer was told the old one."""
    ids = {line["supply_id"] for line in lines if line.get("supply_id")}
    supplies = {s.pk: s for s in Supply.objects.select_for_update().filter(school_id=school_id, pk__in=ids).order_by("pk")}  # two counters cannot sell the last one
    for line in lines:
        details = line.pop("details", "")
        if not (pk := line.pop("supply_id", None)):
            line.pop("quantity", None)
            continue
        supply, quantity = supplies.get(pk), line["quantity"]
        if supply is None:
            raise RuleBroken(f"{line['description']} is no longer in the supplies. Remove it from the receipt.")
        if quantity > supply.quantity:
            raise RuleBroken(f"Only {supply.quantity:,} {supply.name} left." if supply.quantity else f"There is no {supply.name} left.")
        if line["amount"] != supply.price * quantity:
            raise RuleBroken(f"The price of {supply.name} is now {supply.price:,.2f}. Remove it from the receipt and add it again.")
        supply.quantity -= quantity
        extra = ", ".join(filter(None, [f"{quantity:,} pcs" if quantity > 1 else "", details]))
        line["supply"], line["description"] = supply, supply.name + (f" ({extra})" if extra else "")
    Supply.objects.bulk_update(supplies.values(), ["quantity"])


def update_contact(contact, **data):
    for field, value in data.items():
        setattr(contact, field, value)
    contact.save()
    return contact


def next_number(model, school_id):
    """Numbers run without gaps per client. Rows are never deleted, so the highest one is the last one used."""
    School.objects.select_for_update().get(pk=school_id)  # two people cannot take the same number
    return (model.objects.filter(school_id=school_id).aggregate(n=Max("number"))["n"] or 0) + 1


def _paid(rows):
    return rows.filter(voided=False).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")


@transaction.atomic
def create_invoice(user, *, customer, issue_date, due_date, lines, notes=""):
    """customer must already be known to belong to the user's client."""
    rows = [InvoiceLine(**line, amount=(line["quantity"] * line["unit_price"]).quantize(Decimal("0.01"), ROUND_HALF_UP)) for line in lines]
    total = sum(r.amount for r in rows)
    if not 0 < total <= LIMIT:
        raise RuleBroken("The invoice total must be above zero and below 10 billion.")
    invoice = Invoice.objects.create(school_id=user.school_id, number=next_number(Invoice, user.school_id), customer=customer,
                                     issue_date=issue_date, due_date=due_date, notes=notes, total=total, created_by=user)
    for row in rows:
        row.invoice = invoice
    InvoiceLine.objects.bulk_create(rows)
    return invoice


@transaction.atomic
def void_invoice(user, invoice):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.voided:
        raise RuleBroken("This invoice is already void.")
    if _paid(invoice.receipts):
        raise RuleBroken("This invoice has payments. Void them first.")
    invoice.voided = True
    invoice.save(update_fields=["voided"])
    record_event(user, f"Invoice INV-{invoice.number:06d} was voided by {user.name}", user.school)


@transaction.atomic
def record_receipt(user, *, method, amount=None, lines=(), invoice=None, customer=None, payer="", description="", reference=""):
    """invoice and customer must already be known to belong to the user's client. A direct sale may list its items in
    lines; the amount is then their total."""
    if lines:
        lines = [dict(line) for line in lines]
        School.objects.select_for_update().get(pk=user.school_id)  # always before the stock, so two counters never wait for each other
        _take_from_stock(user.school_id, lines)
        amount, description = sum(line["amount"] for line in lines), ", ".join(line["description"] for line in lines)[:200]
        if amount > LIMIT:
            raise RuleBroken("The total must be below 10 billion.")
    if invoice:
        # Locked, so two people cannot both take the balance.
        invoice = Invoice.objects.select_for_update(of=("self",)).select_related("customer").get(pk=invoice.pk)
        if invoice.voided:
            raise RuleBroken("This invoice is void.")
        balance = invoice.total - _paid(invoice.receipts)
        if amount > balance:
            raise RuleBroken(f"Only {balance:,.2f} is still owed on this invoice." if balance else "This invoice is already paid.")
        customer = invoice.customer
        payer = payer or customer.name
        description = description or f"Invoice INV-{invoice.number:06d}"
    payer = payer or (customer.name if customer else "")
    if not payer or not description:
        raise RuleBroken("Enter who paid and what it was for.")
    receipt = Receipt.objects.create(school_id=user.school_id, number=next_number(Receipt, user.school_id), invoice=invoice, customer=customer,
                                     payer=payer, description=description, amount=amount, method=method, reference=reference, received_by=user)
    ReceiptLine.objects.bulk_create([ReceiptLine(receipt=receipt, **line) for line in lines])
    return receipt


@transaction.atomic
def void_receipt(user, receipt, reason):
    School.objects.select_for_update().get(pk=user.school_id)  # before the stock, as in record_receipt
    receipt = Receipt.objects.select_for_update().get(pk=receipt.pk)
    if receipt.voided:
        raise RuleBroken("This receipt is already void.")
    receipt.voided, receipt.void_reason = True, f"{reason} ({timezone.localdate():%Y-%m-%d})"[:200]
    receipt.save(update_fields=["voided", "void_reason"])
    for line in receipt.lines.exclude(supply=None).order_by("supply_id"):
        Supply.objects.filter(pk=line.supply_id).update(quantity=F("quantity") + line.quantity)
    record_event(user, f"Receipt R-{receipt.number:06d} was voided by {user.name}: {reason}", user.school)


@transaction.atomic
def create_expense(user, *, paid_with="", warn=False, **data):
    """data["supplier"] must already belong to the user's client. paid_with is set when it was paid on the spot.
    warn: raise LooksDuplicate when this bill seems to be recorded already."""
    if warn:
        School.objects.select_for_update().get(pk=user.school_id)  # two people saving the same bill: the second is warned
        _warn_of_same_bill(user.school_id, **data)
    expense = Expense.objects.create(school_id=user.school_id, number=next_number(Expense, user.school_id), created_by=user, **data)
    if paid_with:
        ExpensePayment.objects.create(school_id=user.school_id, expense=expense, amount=expense.amount, method=paid_with, paid_by=user)
    return expense


@transaction.atomic
def pay_expense(user, expense, *, amount, method, reference=""):
    """expense must already belong to the user's client."""
    expense = Expense.objects.select_for_update().get(pk=expense.pk)  # two people cannot both pay the balance
    if expense.voided:
        raise RuleBroken("This expense is void.")
    balance = expense.amount - _paid(expense.payments)
    if amount > balance:
        raise RuleBroken(f"Only {balance:,.2f} is still owed on this expense." if balance else "This expense is already paid.")
    return ExpensePayment.objects.create(school_id=user.school_id, expense=expense, amount=amount, method=method, reference=reference, paid_by=user)


@transaction.atomic
def void_expense(user, expense):
    expense = Expense.objects.select_for_update().get(pk=expense.pk)
    if expense.voided:
        raise RuleBroken("This expense is already void.")
    if hasattr(expense, "payroll_salaries") or hasattr(expense, "payroll_government"):
        raise RuleBroken("This expense comes from a payroll. The accounting admin voids it on the Payroll page.")
    if _paid(expense.payments):
        raise RuleBroken("This expense has payments. Void them first.")
    expense.voided = True
    expense.save(update_fields=["voided"])
    record_event(user, f"Expense E-{expense.number:06d} was voided by {user.name}", user.school)


@transaction.atomic
def void_expense_payment(user, payment):
    if not ExpensePayment.objects.filter(pk=payment.pk, voided=False).update(voided=True):
        raise RuleBroken("This payment is already void.")
    record_event(user, f"A payment of {payment.amount:,.2f} on expense E-{payment.expense.number:06d} was voided by {user.name}", user.school)
