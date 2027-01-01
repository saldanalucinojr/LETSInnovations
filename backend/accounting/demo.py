"""The public demo of the Accounting System: a private sample school for each visitor, erased after a day."""
import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from accounts import roles
from accounts.models import User
from insights.models import DailyCount
from insights.services import count
from payroll import services as payroll_services
from schools import backup
from schools.models import School

from . import services
from .models import Customer, Expense, Receipt

DEMO_HOURS = 24
MAX_DEMOS = 100  # the oldest go first, so strangers cannot fill the database
SAFE_HOURS = 1  # a visitor keeps their demo at least this long
ERASED_AT_ONCE = 5  # so nobody waits long for theirs to open
ROLES = {"admin": roles.ACCOUNTING_ADMIN, "finance": roles.FINANCE_OFFICER}


class DemosFull(Exception):
    pass


def _fresh():
    return School.objects.filter(is_demo=True, created_at__gte=timezone.now() - timedelta(hours=DEMO_HOURS))


def school_of(raw_refresh):
    """The visitor's demo school while it lasts, so switching between Admin and Finance officer keeps what they did."""
    if not raw_refresh:
        return None
    try:
        user_id = RefreshToken(raw_refresh)["user_id"]
    except TokenError:
        return None
    school_id = User.objects.filter(pk=user_id).values_list("school_id", flat=True).first()
    return _fresh().filter(pk=school_id).first()


def purge():
    """Makes room for one more demo. Returns how many were erased."""
    # shortcut: runs only when someone starts a demo, so the last ones stay until then; add a scheduled job if that matters
    now, demos = timezone.now(), School.objects.filter(is_demo=True)
    expired = demos.filter(created_at__lt=now - timedelta(hours=DEMO_HOURS)).count()
    extra = demos.count() - (MAX_DEMOS - 1)
    old = demos.filter(created_at__lt=now - timedelta(hours=SAFE_HOURS)).order_by("created_at")
    tried, erased = [], 0
    for _ in range(min(max(expired, extra, 0), ERASED_AT_ONCE)):
        try:
            with transaction.atomic():  # one each: a demo that is in use right now must not stop the visitor who is waiting
                # skip_locked: visitors who arrive together each take a different one
                school = old.exclude(pk__in=tried).select_for_update(skip_locked=True).first()
                if school is None:
                    break
                tried.append(school.pk)
                backup.erase(school)
            erased += 1
        except (ValidationError, IntegrityError, OperationalError):
            pass  # a later start tries it again
    return erased


def start(role, school=None):
    """The user the visitor is logged in as, in their own demo school. Raises DemosFull."""
    if school is None:
        if not purge() and School.objects.filter(is_demo=True).count() >= MAX_DEMOS:
            raise DemosFull
        school = _make_school()
    return User.objects.select_related("school").get(school=school, groups__name=ROLES[role])


@transaction.atomic
def _make_school():
    token = secrets.token_hex(3)
    school = School.objects.create(
        product=School.Product.ACCOUNTING, name=f"Demo Academy {token}", plan=School.Plan.STANDARD, is_demo=True,
        address="12 Sampaguita Street", barangay="San Isidro", city="Quezon City", province="Metro Manila",
    )
    users = {}
    for kind, first, last in (("admin", "Ana", "Reyes"), ("finance", "Ben", "Cruz")):
        # No password: the demo is opened only by its button.
        users[kind] = User.objects.create_user(
            email=f"demo-{kind}-{token}", password=None, name=f"{last}, {first}", first_name=first, last_name=last,
            school=school, status=User.Status.ACTIVE,
        )
        users[kind].groups.set([Group.objects.get(name=ROLES[kind])])
    _seed(school, users["admin"], users["finance"])
    count(DailyCount.Kind.DEMO)
    return school


STUDENTS = [
    ("Santos", "Liam", "Grade 1", "Sampaguita"), ("Garcia", "Sofia", "Grade 1", "Sampaguita"),
    ("Mendoza", "Noah", "Grade 2", "Rosal"), ("Flores", "Althea", "Grade 3", "Ilang-Ilang"),
    ("Ramos", "Gabriel", "Grade 4", "Narra"), ("Torres", "Bianca", "Grade 5", "Molave"),
    ("Aquino", "Joshua", "Grade 6", "Acacia"), ("Villanueva", "Chloe", "Grade 7", "Rizal"),
    ("Castillo", "Ethan", "Grade 8", "Mabini"), ("Navarro", "Jasmine", "Grade 9", "Bonifacio"),
    ("Domingo", "Adrian", "Grade 10", "Luna"), ("Salazar", "Kyla", "Grade 11", "STEM"),
]


def _move(model, row, when):
    """created_at fills itself in, so sample history is dated afterwards."""
    model.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=when))


def _seed(school, admin, finance):
    today = timezone.localdate()
    students = [
        services.create_customer(
            school, kind=Customer.Kind.STUDENT, code=f"1365000000{n:02d}", name=f"{last}, {first}", first_name=first, last_name=last,
            grade=grade, section=section, guardian_name=f"{last}, Maria", phone=f"09170000{n:03d}",
        )
        for n, (last, first, grade, section) in enumerate(STUDENTS, 1)
    ]
    # (days ago billed, share of the bill already paid)
    history = [(150, 1), (125, 1), (100, 1), (80, "0.5"), (65, 1), (45, "0.25"), (30, 1), (20, "0.5"), (10, 0), (3, 0)]
    for student, (ago, paid) in zip(students, history):
        issued = today - timedelta(days=ago)
        invoice = services.create_invoice(
            admin, customer=student, issue_date=issued, due_date=issued + timedelta(days=30),
            lines=[{"description": "Tuition fee", "quantity": Decimal(1), "unit_price": Decimal("12000.00")},
                   {"description": "Books", "quantity": Decimal(1), "unit_price": Decimal("2500.00")}],
        )
        if paid := Decimal(paid):
            receipt = services.record_receipt(finance, method="Cash", amount=invoice.total * paid, invoice=invoice)
            _move(Receipt, receipt, max(ago - 5, 0))

    holder = services.create_supply(admin, name="ID holder", price=Decimal("50.00"), quantity=120)
    services.create_supply(admin, name="PE uniform", price=Decimal("350.00"), quantity=40)
    services.record_receipt(finance, method="GCash", payer="Walk-in parent",
                            lines=[{"supply_id": holder.pk, "quantity": 2, "amount": Decimal("100.00"), "description": holder.name}])

    supplier = services.create_supplier(school, name="Metro Office Supply")
    bills = [(Expense.Category.UTILITIES, "Electricity bill", 40, "8450.00", "Cash"), (Expense.Category.SUPPLIES, "Bond paper and ink", 25, "3200.00", "Cash"),
             (Expense.Category.REPAIRS, "Classroom fan repair", 12, "1800.00", "GCash"), (Expense.Category.UTILITIES, "Water bill", 5, "2150.00", "")]
    for category, description, ago, amount, paid_with in bills:
        day = today - timedelta(days=ago)
        expense = services.create_expense(admin, supplier=supplier, category=category, description=description,
                                          bill_date=day, due_date=day + timedelta(days=15), amount=Decimal(amount), paid_with=paid_with)
        _move(Expense, expense, ago)
        expense.payments.update(created_at=timezone.now() - timedelta(days=ago))

    for first, last, position, salary in (("Maria", "Santos", "Teacher", "22000.00"), ("Jose", "Bautista", "Teacher", "24000.00"), ("Pedro", "Gomez", "Janitor", "14000.00")):
        payroll_services.create_employee(admin, name=f"{last}, {first}", first_name=first, last_name=last, position=position, monthly_salary=Decimal(salary))
