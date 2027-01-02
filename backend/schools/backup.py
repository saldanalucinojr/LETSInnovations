"""One school's whole data in a ZIP, erasing a school, and putting an erased one back.

A backup holds readable CSV files, the uploaded files, and a restore/ folder the system reads. Passwords are never in it.
"""

import csv
import hashlib
import io
import json
import logging
import re
import tempfile
import zipfile
from datetime import date, datetime, time

from django.apps import apps
from django.contrib.auth.models import Group
from django.db import InterfaceError, OperationalError, models, transaction
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from accounts import roles, selectors as accounts_selectors, services as account_services

from .models import School
from .services import LOGO_TYPES

logger = logging.getLogger(__name__)

FORMAT = 1
MAX_UNPACKED_BYTES = 500 * 1024 * 1024
BATCH = 500
FILE_TABLES = ("schools.SchoolLogo", "files.SchoolFile")
FILE_BATCH = 1  # up to 5 MB each, and the database driver needs several times that

# Every table that holds a school's data, how a row reaches its school, and the name of its CSV file. A table comes after the
# ones it points to: restoring goes down the list and erasing goes up. A test fails when a new model is missing here.
TABLES = [
    ("accounts.User", "school", "Users"),
    ("accounts.EmployeeDetails", "user__school", "Staff details"),
    ("accounts.TeacherRegistration", "school", "Teacher registrations"),
    ("schools.SchoolLogo", "school", None),
    ("academics.SchoolYear", "school", "School years"),
    ("academics.Section", "school", "Sections"),
    ("academics.Subject", "school", "Subjects"),
    ("academics.SectionSubject", "school", "Subjects of sections"),
    ("academics.TimetableSlot", "school", "Timetable"),
    ("cashier.Student", "school", "Students"),
    ("enrollment.StudentDetails", "student__school", "Student details"),
    ("enrollment.Application", "school", "Registrations"),
    ("academics.Grade", "school", "Grades"),
    ("cashier.Payment", "school", "Payments"),
    ("cashier.PaymentLine", "payment__school", "Payment items"),
    ("chat.Message", "school", "Chat Box"),
    ("announcements.SchoolAnnouncement", "school", "Announcements"),
    ("files.SchoolFile", "school", "Files"),
    ("accounting.Customer", "school", "Students and payers"),
    ("accounting.Registration", "school", "Student registrations"),
    ("accounting.Supplier", "school", "Suppliers"),
    ("accounting.Supply", "school", "Supplies"),
    ("accounting.Invoice", "school", "Invoices"),
    ("accounting.InvoiceLine", "invoice__school", "Invoice items"),
    ("accounting.Receipt", "school", "Receipts"),
    ("accounting.ReceiptLine", "receipt__school", "Receipt items"),
    ("accounting.Expense", "school", "Expenses"),
    ("accounting.ExpensePayment", "school", "Expense payments"),
    ("payroll.Employee", "school", "Employees"),
    ("payroll.EmployeeRegistration", "school", "Employee registrations"),
    ("payroll.Deduction", "school", "Repeating deductions"),
    ("payroll.PayrollRates", "school", "Payroll rates"),
    ("payroll.Payroll", "school", "Payrolls"),
    ("payroll.Payslip", "payroll__school", "Payslips"),
    ("payroll.PayslipDeduction", "payslip__payroll__school", "Payslip deductions"),
    ("accounts.AuditEvent", "school", "Activity log"),
    ("insights.DailyCount", "school", "Log ins per day"),
]
LEFT_OUT = {
    "accounts.User": {"password", "is_superuser", "last_seen"},
    "accounts.TeacherRegistration": {"password"},
    "enrollment.Application": {"password"},
    "accounting.Registration": {"password"},
    "payroll.EmployeeRegistration": {"password"},
    "schools.School": {"id", "deleted_at", "backed_up_at", "unseen"},
}

README = """Backup of {name} ({product})
Made on {made}

This file holds personal data. Keep it private, and delete copies you no longer need.

- The .csv files open in Excel. If a long number such as an LRN shows as 1.23E+11, widen the column.
- The "files" folder has the logo and the files the school uploaded.
- The "restore" folder is what the system reads to bring the school back. Do not change this ZIP file:
  a changed one cannot be restored.

Passwords are not in this backup.
"""


def _fields(label, model):
    return [f for f in model._meta.concrete_fields if f.name not in LEFT_OUT.get(label, ())]


def _rows(label, path, school):
    rows = apps.get_model(label).objects.filter(**{path: school}).order_by("pk")
    if label in FILE_TABLES:
        return rows.defer("data")  # read one file at a time, so a full school does not fill the server's memory
    if label == "accounts.User":
        return rows.prefetch_related("groups")
    return rows


# ---------- making a backup ----------
def _plain(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return str(value)  # Decimal


def _entry_of(label, obj):
    """Where the bytes of an uploaded file or logo go in the ZIP."""
    if label == "schools.SchoolLogo":
        return "files/logo" + (".png" if obj.content_type == "image/png" else ".jpg")
    return f"files/{obj.pk}-{re.sub(r'[^\w. -]', '_', obj.name)}"


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, list):
        return ", ".join(map(str, value))
    # Excel runs a cell that starts like a formula, and some of this text was typed by the public. A phone number may keep its +.
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"[+-]?[0-9 ()-]+", value):
        return "'" + value
    return value


class _Writer:
    """Adds entries to the ZIP and keeps the checksum of each one."""

    def __init__(self, file):
        self.zip = zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED)
        self.sums = {}

    def add(self, name, chunks):
        digest = hashlib.sha256()
        with self.zip.open(name, "w") as entry:
            for chunk in chunks:
                digest.update(chunk)
                entry.write(chunk)
        self.sums[name] = digest.hexdigest()


def _csv(rows):
    for n, row in enumerate(rows):
        out = io.StringIO()
        csv.writer(out).writerow(map(_cell, row))
        yield out.getvalue().encode("utf-8-sig" if n == 0 else "utf-8")


def _readable(label, path, school, names):
    """The CSV rows of one table. A link to another row shows that row's name or number."""
    model = apps.get_model(label)
    fields = [f for f in _fields(label, model) if not f.primary_key and f.related_model is not School and not isinstance(f, models.BinaryField)
              and f.name != "must_change_password"]
    is_user = label == "accounts.User"
    yield [f.verbose_name.capitalize() for f in fields] + (["Role"] if is_user else [])
    mine = names[label] = {}
    for obj in _rows(label, path, school).iterator(chunk_size=BATCH):
        cells = [names.get(f.related_model._meta.label, {}).get(getattr(obj, f.attname), "") if f.is_relation else getattr(obj, f.attname) for f in fields]
        mine[obj.pk] = next((str(getattr(obj, a)) for a in ("name", "number", "receipt_no") if hasattr(obj, a)), " / ".join(str(c) for c in cells[:2]))
        yield cells + ([obj.role] if is_user else [])


def _restorable(label, path, school):
    model = apps.get_model(label)
    fields = _fields(label, model)
    for obj in _rows(label, path, school).iterator(chunk_size=BATCH):
        row = {f.attname: _entry_of(label, obj) if isinstance(f, models.BinaryField) else getattr(obj, f.attname) for f in fields}
        if label == "accounts.User":
            row["role"] = obj.role
        yield json.dumps(row, default=_plain, ensure_ascii=False).encode() + b"\n"


@transaction.atomic
def make_backup(*, actor, school):
    """Returns an open temporary file. The school's row stays locked meanwhile, so no receipt or grade is added halfway."""
    school = School.objects.select_for_update().get(pk=school.pk)
    now = timezone.now()
    out = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024)
    writer, names, counts = _Writer(out), {}, {}
    for label, path, title in TABLES:
        counts[label] = _rows(label, path, school).count()
        if not counts[label]:
            continue
        if title:
            writer.add(f"{title}.csv", _csv(_readable(label, path, school, names)))
        writer.add(f"restore/{label}.jsonl", _restorable(label, path, school))
        if label in FILE_TABLES:
            for obj in _rows(label, path, school).iterator(chunk_size=1):
                writer.add(_entry_of(label, obj), [bytes(obj.data)])
    writer.add("README.txt", [README.format(name=school.name, product=school.get_product_display(), made=timezone.localtime(now).strftime("%B %d, %Y %H:%M")).encode()])
    manifest = {"format": FORMAT, "made_at": now, "counts": counts, "sha256": writer.sums,
                "school": {f.attname: getattr(school, f.attname) for f in _fields("schools.School", School)}}
    text = json.dumps(manifest, default=_plain, ensure_ascii=False).encode()
    writer.zip.writestr("restore/manifest.json", text)
    writer.zip.writestr("restore/manifest.sha256", hashlib.sha256(text).hexdigest())
    writer.zip.close()
    school.backed_up_at = now
    school.save(update_fields=["backed_up_at"])
    account_services.record_event(actor, f"{actor.name} downloaded a backup of {school.name} ({school.product})")  # kept apart from the school, so erasing it keeps this
    out.seek(0)
    return out


# ---------- erasing ----------
@transaction.atomic
def erase(school):
    """Delete the school and everything it owns. The caller has checked that this is allowed."""
    OutstandingToken.objects.filter(user__school=school).delete()
    try:
        for label, path, _ in reversed(TABLES):
            apps.get_model(label).objects.filter(**{path: school}).delete()
        school.delete()
    except ProtectedError:
        raise ValidationError({"detail": "A user of this school is named on another school's records, so the school cannot be erased."})


# ---------- restoring ----------
class BadBackup(Exception):
    pass


def _open_checked(upload):
    """The ZIP and its manifest, once every entry matches its checksum. This finds damage and careless edits. Someone who
    rewrites the checksums too gets past it, so restore() never trusts what a row says about rights, passwords or its school."""
    archive = zipfile.ZipFile(upload)
    if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED_BYTES:
        raise BadBackup
    text = archive.read("restore/manifest.json")
    if hashlib.sha256(text).hexdigest() != archive.read("restore/manifest.sha256").decode():
        raise BadBackup
    manifest = json.loads(text)
    if manifest["format"] != FORMAT:
        raise BadBackup
    for name, expected in manifest["sha256"].items():
        digest = hashlib.sha256()
        with archive.open(name) as entry:
            while chunk := entry.read(1024 * 1024):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise BadBackup
    return archive, manifest


def _new_school(saved):
    names = {f.attname: f for f in _fields("schools.School", School)}
    school = School(**{k: names[k].to_python(v) for k, v in saved.items() if k in names and k != "created_at"})
    taken = School.objects.filter(models.Q(name__iexact=school.name, product=school.product) | models.Q(slug=school.slug)).first()
    if taken:
        where = "is in the Trash. Restore it from there" if taken.deleted_at else "is still in the system. A backup restores only a school that was deleted forever"
        raise ValidationError({"file": f"{taken.name} {where}."})
    school.full_clean(exclude=["phone", "email"])
    school.save()
    School.objects.filter(pk=school.pk).update(created_at=School._meta.get_field("created_at").to_python(saved["created_at"]))
    return school


class _Restorer:
    def __init__(self, archive, manifest, school):
        self.archive, self.manifest, self.school = archive, manifest, school
        self.ids = {}  # {table: {id in the backup: new id}}
        self.renamed = []
        self._former = None

    def _former_user(self):
        """Stands in for someone the records must name but the backup does not have: a user who had moved to another school."""
        if self._former is None:
            User = apps.get_model("accounts.User")
            self._former = User(email=accounts_selectors.free_login(f"former-user-{self.school.pk}"), name="Former user", school=self.school, status=User.Status.SUSPENDED)
            self._former.set_unusable_password()
            self._former.save()
        return self._former.pk

    def _value(self, field, value):
        if field.related_model is School:
            return self.school.pk
        if field.is_relation:
            label = field.related_model._meta.label
            found = self.ids.get(label, {}).get(value)
            if found is None and not field.null:
                if label != "accounts.User":
                    raise BadBackup
                return self._former_user()
            return found
        if isinstance(field, models.BinaryField):
            return self.archive.read(value)
        return field.to_python(value)

    def table(self, label):
        name = f"restore/{label}.jsonl"
        ids = self.ids[label] = {}
        if name not in self.manifest["sha256"]:
            return
        fields = {f.attname: f for f in _fields(label, apps.get_model(label)) if not f.primary_key}
        batch, size = [], FILE_BATCH if label in FILE_TABLES else BATCH
        with self.archive.open(name) as lines:
            for line in lines:
                batch.append(json.loads(line))
                if len(batch) == size:
                    self._save(label, fields, batch, ids)
                    batch = []
        if batch:
            self._save(label, fields, batch, ids)
        if len(ids) != self.manifest["counts"][label]:
            raise BadBackup

    def _save(self, label, fields, batch, ids):
        model = apps.get_model(label)
        rows = [{k: self._value(fields[k], v) for k, v in row.items() if k in fields} for row in batch]
        objects = [model(**row) for row in rows]
        if label == "accounts.User":
            self._prepare_users(objects)
        if label == "schools.SchoolLogo" and not all(any(o.data.startswith(s) and o.content_type == t for s, t in LOGO_TYPES.items()) for o in objects):
            raise BadBackup
        model.objects.bulk_create(objects)
        # Saving stamped these with today. Put the real dates back.
        stamped = [k for k, f in fields.items() if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False)]
        if stamped:
            for obj, row in zip(objects, rows):
                for k in stamped:
                    setattr(obj, k, row[k])
            model.objects.bulk_update(objects, stamped)
        ids.update((row["id"], obj.pk) for row, obj in zip(batch, objects))
        if label == "accounts.User":
            self._give_roles(objects, batch)

    def _prepare_users(self, users):
        """Nobody keeps a password, and no one becomes a super admin, whatever the file says."""
        for user in users:
            user.is_superuser = False
            user.set_unusable_password()
            wanted = user.email = user.email.strip().lower()
            if accounts_selectors.email_taken(wanted):
                name, at, domain = wanted.partition("@")
                n = 2
                while accounts_selectors.email_taken(user.email) or any(u is not user and u.email == user.email for u in users):
                    user.email, n = f"{name}-{n}{at}{domain}", n + 1
                self.renamed.append({"name": user.name, "old": wanted, "new": user.email})

    def _give_roles(self, users, batch):
        groups = {g.name: g.pk for g in Group.objects.filter(name__in=roles.PRODUCT_ROLES[self.school.product])}
        through = apps.get_model("accounts.User").groups.through
        through.objects.bulk_create([through(user_id=u.pk, group_id=groups[row["role"]]) for u, row in zip(users, batch) if row.get("role") in groups])


def restore(*, actor, upload):
    """Bring back a school that was deleted forever. All or nothing. Returns the school, its admin with a new password, and
    the log in names that had to change because someone else has them now."""
    try:
        with transaction.atomic():
            archive, manifest = _open_checked(upload)
            school = _new_school(manifest["school"])
            work = _Restorer(archive, manifest, school)
            for label, _, _ in TABLES:
                work.table(label)
            School.objects.filter(pk=school.pk).update(backed_up_at=datetime.fromisoformat(manifest["made_at"]))
            admin = accounts_selectors.users_of_school(school.pk).filter(groups__name=roles.PRODUCT_ADMIN[school.product]).exclude(status="Suspended").order_by("pk").first()
            password = account_services.make_temporary_password() if admin else None
            if admin:
                account_services.reset_user_password(actor=actor, user=admin, password=password)
            account_services.record_event(actor, f"{school.name} ({school.product}) was restored from a backup")
    except ValidationError:
        raise
    except Exception as e:
        # A file that is not ours can fail in any of these steps, and nothing was saved. Database trouble is not the file's fault.
        if isinstance(e, (OperationalError, InterfaceError)):
            raise
        logger.warning("A backup could not be restored", exc_info=True)
        raise ValidationError({"file": "This is not a complete backup file from this system, or it was changed. Nothing was restored."}) from e
    school.refresh_from_db()
    return {"school": school, "admin": admin, "temporary_password": password, "renamed": work.renamed}
