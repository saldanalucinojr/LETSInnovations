import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import AuditEvent, User
from cashier.models import Student
from cashier.services import post_payment
from accounts.roles import ROLE_NAMES
from schools.models import School

SUPER_ADMIN_EMAIL = "superadmin@letsolution.example"

SCHOOLS = [
    ("Greenfield Academy", "Standard", "Active", 200),
    ("St. Mary’s School", "Standard", "Active", 120),
    ("Riverside Elementary", "Trial", "Active", 9),
    ("Hillcrest College", "Standard", "Suspended", 400),
]

# name, email, school, role, status, minutes since last login (None = never)
USERS = [
    ("Grace Okafor", "grace@greenfield.example", "Greenfield Academy", "School admin", "Active", 35),
    ("Daniel Reyes", "daniel@greenfield.example", "Greenfield Academy", "Teacher", "Active", 190),
    ("Priya Nair", "priya@greenfield.example", "Greenfield Academy", "Registrar", "Active", 1500),
    ("Tomas Weber", "tomas@greenfield.example", "Greenfield Academy", "Cashier", "Invited", None),
    ("Lena Fischer", "lena@greenfield.example", "Greenfield Academy", "Cashier", "Active", 4300),
    ("Joseph Mensah", "joseph@stmarys.example", "St. Mary’s School", "School admin", "Active", 12),
    ("Amara Obi", "amara@stmarys.example", "St. Mary’s School", "Teacher", "Active", 600),
    ("Helen Park", "helen@stmarys.example", "St. Mary’s School", "Registrar", "Suspended", 20000),
    ("Samuel Cole", "samuel@stmarys.example", "St. Mary’s School", "Cashier", "Active", 90),
    ("Nora Khan", "nora@riverside.example", "Riverside Elementary", "School admin", "Active", 5),
    ("Victor Lim", "victor@riverside.example", "Riverside Elementary", "Cashier", "Invited", None),
    ("Ruth Adeyemi", "ruth@hillcrest.example", "Hillcrest College", "School admin", "Active", 30000),
    ("Mark Santos", "mark@hillcrest.example", "Hillcrest College", "Cashier", "Active", 31000),
    ("Ivy Chen", "ivy@hillcrest.example", "Hillcrest College", "Registrar", "Active", 40000),
]


class Command(BaseCommand):
    help = "Load fake schools, users and one super admin for local development. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument("--reset-password", action="store_true", help="Give the test super admin a new password.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("Refusing to load test data because DEBUG is off.")
        now = timezone.now()
        groups = {name: Group.objects.get_or_create(name=name)[0] for name in ROLE_NAMES}

        schools = {}
        for name, plan, status, days_old in SCHOOLS:
            school, _ = School.objects.update_or_create(name=name, defaults={"plan": plan, "status": status})
            School.objects.filter(pk=school.pk).update(created_at=now - timedelta(days=days_old))
            schools[name] = school

        for name, email, school_name, role, status, minutes in USERS:
            user = User.objects.filter(email__iexact=email).first() or User(email=email)
            user.name, user.school, user.status = name, schools[school_name], status
            user.last_login = now - timedelta(minutes=minutes) if minutes is not None else None
            if not user.pk:
                user.set_unusable_password()  # school users cannot log in yet; only super admins can
            user.save()
            user.groups.set([groups[role]])

        admin = User.objects.filter(email__iexact=SUPER_ADMIN_EMAIL).first()
        password = None
        if admin is None or opts["reset_password"]:
            password = secrets.token_urlsafe(14)
            if admin is None:
                admin = User.objects.create_superuser(SUPER_ADMIN_EMAIL, password, name="Super Admin")
            else:
                admin.set_password(password)
                admin.save(update_fields=["password"])

        school_admin_password = None
        school_admins = User.objects.filter(groups__name__in=["School admin", "Cashier"], is_superuser=False)
        if opts["reset_password"] or any(not u.has_usable_password() for u in school_admins):
            school_admin_password = secrets.token_urlsafe(14)
            for u in school_admins:
                u.set_password(school_admin_password)
                u.save(update_fields=["password"])

        self.seed_cashier_data(schools)

        AuditEvent.objects.filter(school__isnull=True).delete()  # older sample events had no school
        if not AuditEvent.objects.exists():
            for minutes, text, school_name in [
                (60 * 24 * 30, "Hillcrest College was suspended", "Hillcrest College"),
                (300, "Riverside Elementary was added on the Trial plan", "Riverside Elementary"),
                (25, "Joseph Mensah was invited to St. Mary’s School as School admin", "St. Mary’s School"),
            ]:
                event = AuditEvent.objects.create(actor=admin, text=text, school=schools[school_name])
                AuditEvent.objects.filter(pk=event.pk).update(created_at=now - timedelta(minutes=minutes))

        self.stdout.write(self.style.SUCCESS(f"{len(schools)} schools and {len(USERS)} school users ready."))
        if school_admin_password:
            self.stdout.write(f"School admins and cashiers (all share it, dev only): password (shown once): {school_admin_password}")
        if password:
            self.stdout.write(f"Super admin: {SUPER_ADMIN_EMAIL}\nPassword (shown once): {password}")
        else:
            self.stdout.write(f"Super admin {SUPER_ADMIN_EMAIL} already exists. Use --reset-password for a new password.")

    def seed_cashier_data(self, schools):
        samples = {
            "Greenfield Academy": [
                ("GA-1001", "Ana Cruz", "Grade 3", "Maria Cruz", "0917 555 0101"),
                ("GA-1002", "Ben Diaz", "Grade 5", "Carlo Diaz", "0917 555 0102"),
                ("GA-1003", "Chloe Tan", "Grade 7", "Jenny Tan", "0917 555 0103"),
                ("GA-1004", "Dylan Reyes", "Grade 7", "Rosa Reyes", "0917 555 0104"),
                ("GA-1005", "Ella Santos", "Grade 9", "Ramon Santos", "0917 555 0105"),
                ("GA-1006", "Finn Garcia", "Grade 10", "Lita Garcia", "0917 555 0106"),
            ],
            "St. Mary’s School": [
                ("SM-2001", "Grace Lim", "Grade 2", "Peter Lim", "0918 555 0201"),
                ("SM-2002", "Hugo Ramos", "Grade 4", "Ines Ramos", "0918 555 0202"),
                ("SM-2003", "Iris Navarro", "Grade 6", "Leo Navarro", "0918 555 0203"),
            ],
        }
        payments = {
            "Greenfield Academy": [("GA-1001", "Tuition Fee", "12500.00", "Cash"), ("GA-1001", "School Uniform", "1800.00", "Cash"),
                                   ("GA-1002", "Tuition Fee", "12500.00", "Bank transfer"), ("GA-1003", "Textbooks", "3200.50", "Card"),
                                   ("GA-1004", "Student ID Fee", "250.00", "Cash"), ("GA-1005", "Tuition Fee", "6250.00", "Mobile money")],
            "St. Mary’s School": [("SM-2001", "Tuition Fee", "9000.00", "Cash"), ("SM-2002", "Textbooks", "2100.00", "Cash")],
        }
        for school_name, rows in samples.items():
            school = schools[school_name]
            if Student.objects.filter(school=school).exists():
                continue
            students = {no: Student.objects.create(school=school, student_no=no, name=n, grade=g, guardian_name=gn, guardian_phone=ph) for no, n, g, gn, ph in rows}
            cashier = User.objects.filter(school=school, groups__name="Cashier", status="Active").first()
            for no, category, amount, method in payments[school_name]:
                post_payment(actor=cashier, student=students[no], items=[{"category": category, "amount": amount}], method=method)
            if school_name == "Greenfield Academy":  # one student paying for several things on one receipt
                post_payment(actor=cashier, student=students["GA-1006"], method="Cash", items=[
                    {"category": "Tuition Fee", "amount": "6250.00"},
                    {"category": "School Uniform", "description": "PE shirt and shorts", "amount": "850.00"},
                    {"category": "Textbooks", "description": "Grade 10 set", "amount": "1800.00"},
                ])
