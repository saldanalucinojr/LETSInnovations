"""The super admin's side of a school: its details, the Trash, the backup, erasing and restoring."""

import csv
import io
import json
import zipfile
from datetime import date, datetime, time, timedelta, timezone as tz
from decimal import Decimal
from hashlib import sha256

from django.apps import apps
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.utils import timezone

from accounts.models import AuditEvent, User
from accounts.roles import PRODUCT_ADMIN, PRODUCT_ROLES
from accounts.tests import PASSWORD, ApiTestCase, make_user, sign_in_as
from schools import backup
from schools.models import School
from schools.test_logo import PNG

OLD = datetime(2025, 3, 4, 5, 6, 7, tzinfo=tz.utc)
FORCED = {"day": 2, "quarter": 3, "score": Decimal("88.50"), "start_time": time(8), "end_time": time(9), "content_type": "image/png", "status": "Active",
          "date": timezone.localdate()}  # a daily count older than a year is removed at the next log in


def fill(school):
    """Two rows in every table of the school with every field set, so a field the backup forgets is seen. Returns nothing."""
    made = {}
    for label, _, _ in backup.TABLES:
        model = apps.get_model(label)
        single = any(f.related_model in (School, User) and f.one_to_one and not f.null for f in model._meta.concrete_fields)
        for n in (1,) if single else (1, 2):
            values = {}
            for f in model._meta.concrete_fields:
                if f.primary_key or f.name in ("password", "is_superuser"):
                    continue
                if f.related_model is School:
                    values[f.attname] = school.pk
                elif f.is_relation:
                    rows = made.get(f.related_model._meta.label)
                    assert rows, f"{label} comes before {f.related_model._meta.label}"
                    values[f.attname] = rows[min(n, len(rows)) - 1]
                elif f.name in FORCED and not (f.name == "status" and f.choices and "Active" not in dict(f.choices)):
                    values[f.name] = FORCED[f.name]
                elif f.choices:
                    values[f.name] = f.choices[-1][0]
                elif isinstance(f, models.EmailField) or (label == "accounts.User" and f.name == "email"):
                    values[f.name] = f"{school.pk}-{n}-{model.__name__.lower()}@fill.example"
                elif isinstance(f, models.DateTimeField):
                    values[f.name] = OLD + timedelta(hours=n)
                elif isinstance(f, models.DateField):
                    values[f.name] = date(2025, 6, n)
                elif isinstance(f, models.BooleanField):
                    values[f.name] = n == 1
                elif isinstance(f, models.DecimalField):
                    values[f.name] = Decimal(f"{n}2.34")
                elif isinstance(f, models.IntegerField):
                    values[f.name] = n
                elif isinstance(f, models.JSONField):
                    values[f.name] = ["ID photo"]
                elif isinstance(f, models.BinaryField):
                    values[f.name] = PNG + bytes([n, 0, 255])
                else:
                    values[f.name] = f"ñ{n}{f.name}"[: f.max_length]
            obj = model.objects.create(**values)
            model.objects.filter(pk=obj.pk).update(**{f.name: OLD for f in model._meta.concrete_fields if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False)})
            made.setdefault(label, []).append(obj.pk)
    for pk, role in zip(made["accounts.User"], (PRODUCT_ADMIN[school.product], PRODUCT_ROLES[school.product][-1])):
        User.objects.get(pk=pk).groups.set([Group.objects.get(name=role)])


def snapshot(school):
    """Everything the school owns, with each link as the position of the row it points to, because ids change on a restore."""
    place, out = {}, {}
    for label, path, _ in backup.TABLES:
        model = apps.get_model(label)
        rows = list(model.objects.filter(**{path: school}).order_by("pk"))
        place[label] = {r.pk: n for n, r in enumerate(rows)}
        out[label] = []
        for r in rows:
            row = {}
            for f in model._meta.concrete_fields:
                if f.primary_key or f.related_model is School or f.name in ("password", "last_seen", "must_change_password"):
                    continue
                value = getattr(r, f.attname)
                if f.is_relation:
                    value = value if value is None else place[f.related_model._meta.label].get(value)  # a super admin is not part of a school, so their link becomes empty
                row[f.name] = bytes(value) if isinstance(value, memoryview) else value
            if label == "accounts.User":
                row["role"] = r.role
            out[label].append(row)
    details = {f.name: getattr(school, f.name) for f in School._meta.concrete_fields if f.name not in ("id", "deleted_at", "backed_up_at", "unseen")}
    return details, out


class ManageTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        sign_in_as(self.client, self.super_admin)
        self.url = f"/api/v1/schools/{self.school_a.pk}/"

    def backup(self, school=None):
        r = self.client.post(f"/api/v1/schools/{(school or self.school_a).pk}/backup/", {"password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200)
        return b"".join(r.streaming_content)

    def restore(self, data):
        return self.client.post("/api/v1/schools/restore/", {"file": SimpleUploadedFile("b.zip", data)}, format="multipart")

    def to_trash(self, school, days=31):
        self.assertEqual(self.client.post(f"/api/v1/schools/{school.pk}/trash/").status_code, 200)
        School.objects.filter(pk=school.pk).update(deleted_at=timezone.now() - timedelta(days=days))

    def erase(self, school, **data):
        return self.client.post(f"/api/v1/schools/{school.pk}/erase/", {"name": school.name, "password": PASSWORD, **data}, format="json")


class EditTests(ManageTestCase):
    def test_details_change_but_not_the_product_or_link(self):
        slug = self.school_a.slug
        r = self.client.patch(self.url, {"name": "New Name", "email": "A@B.example", "tin": "123-456-789", "city": "Cebu City", "slug": "x", "product": "Accounting"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.school_a.refresh_from_db()
        self.assertEqual((self.school_a.name, self.school_a.email, self.school_a.city, self.school_a.slug, self.school_a.product), ("New Name", "a@b.example", "Cebu City", slug, "SIS"))

    def test_a_name_in_use_is_refused_even_from_the_trash(self):
        self.to_trash(self.school_b)
        self.assertEqual(self.client.patch(self.url, {"name": "school b"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(self.url, {"name": "SCHOOL A"}, format="json").status_code, 200)

    def test_only_an_accounting_trial_has_a_last_day(self):
        self.assertEqual(self.client.patch(self.url, {"trial_ends_on": "2027-02-01"}, format="json").status_code, 400)
        shop = School.objects.create(name="Shop", product="Accounting", plan="Trial")
        r = self.client.patch(f"/api/v1/schools/{shop.pk}/", {"trial_ends_on": "2027-02-01"}, format="json")
        self.assertEqual((r.status_code, r.json()["trial_ends_on"]), (200, "2027-02-01"))

    def test_the_logo_goes_to_that_school_only(self):
        r = self.client.post(f"{self.url}logo/", {"file": SimpleUploadedFile("l.png", PNG)}, format="multipart")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.client.get(f"{self.url}logo/").content, PNG)
        self.assertEqual(self.client.get(f"/api/v1/schools/{self.school_b.pk}/logo/").status_code, 204)

    def test_only_the_super_admin(self):
        sign_in_as(self.client, self.admin_a)
        for method, path in (("patch", ""), ("get", "logo/"), ("post", "logo/"), ("post", "trash/"), ("delete", "trash/"), ("post", "backup/"), ("post", "erase/")):
            self.assertEqual(getattr(self.client, method)(self.url + path).status_code, 403, (method, path))
        self.assertEqual(self.client.post("/api/v1/schools/restore/").status_code, 403)


class TrashTests(ManageTestCase):
    def test_the_school_is_locked_out_and_comes_back(self):
        School.objects.filter(pk=self.school_a.pk).update(registration_open=True)
        theirs, public = self.client_class(), f"/api/v1/enroll/{self.school_a.slug}/"
        sign_in_as(theirs, self.admin_a)
        self.assertEqual((theirs.get("/api/v1/auth/me/").status_code, theirs.get(public).json()["open"]), (200, True))
        self.to_trash(self.school_a)
        self.assertEqual(theirs.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(theirs.post("/api/v1/auth/refresh/").status_code, 401)
        self.assertFalse(self.client_class().get(public).json()["open"])
        login = {"email": self.admin_a.email, "password": PASSWORD}
        self.assertEqual(self.client_class().post("/api/v1/auth/login/", login, format="json").status_code, 401)
        self.assertNotIn(self.admin_a.email, [u["email"] for u in self.client.get("/api/v1/users/").json()])
        self.assertEqual(self.client.patch(self.url, {"plan": "Standard"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(f"{self.url}trash/").status_code, 200)
        self.assertEqual(self.client_class().post("/api/v1/auth/login/", login, format="json").status_code, 200)

    def test_every_condition_of_delete_forever(self):
        a = self.school_a
        self.assertEqual(self.erase(a).status_code, 400)  # not in the Trash
        self.to_trash(a)
        self.assertIn("backup", self.erase(a).json()["detail"])  # none yet
        School.objects.filter(pk=a.pk).update(backed_up_at=OLD)
        self.assertIn("backup", self.erase(a).json()["detail"])  # older than the Trash
        self.backup()
        self.assertIn("password", self.erase(a, password="wrong").json())
        self.assertIn("name", self.erase(a, name="school a").json())
        School.objects.filter(pk=a.pk).update(deleted_at=timezone.now() - timedelta(days=29))
        self.assertEqual(self.erase(a).status_code, 400)  # too early
        self.assertTrue(School.objects.filter(pk=a.pk).exists())
        School.objects.filter(pk=a.pk).update(deleted_at=timezone.now() - timedelta(days=30, minutes=1))
        self.assertEqual(self.erase(a).status_code, 204)
        self.assertFalse(School.objects.filter(pk=a.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(text="School A (SIS) was deleted forever").exists())


class BackupTests(ManageTestCase):
    def test_every_table_with_a_link_to_a_school_is_backed_up(self):
        listed = {label for label, _, _ in backup.TABLES}
        reach = {School._meta.label, User._meta.label} | listed
        reach |= {"announcements.AnnouncementRead", "announcements.SchoolAnnouncementRead", "chat.ChatRead"}  # go with their user, and are not worth restoring
        ours = {c.name for c in apps.get_app_configs() if (c.path and "site-packages" not in c.path)}
        for model in apps.get_models():
            if model._meta.app_config.name in ours and any(f.related_model and f.related_model._meta.label in reach for f in model._meta.concrete_fields):
                self.assertIn(model._meta.label, reach, "Add it to backup.TABLES")

    def test_the_password_is_asked_each_time_and_it_is_logged(self):
        for body in ({}, {"password": "wrong"}):
            self.assertEqual(self.client.post(f"{self.url}backup/", body, format="json").status_code, 400)
        self.backup()
        self.school_a.refresh_from_db()
        self.assertIsNotNone(self.school_a.backed_up_at)
        self.assertTrue(AuditEvent.objects.filter(text__contains="downloaded a backup of School A").exists())

    def test_no_password_and_nothing_of_another_school_is_inside(self):
        fill(self.school_a)
        fill(self.school_b)
        User.objects.filter(school=self.school_a).update(password="pbkdf2_sha256$SECRETHASH")
        apps.get_model("payroll.EmployeeRegistration").objects.update(password="pbkdf2_sha256$SECRETHASH")
        with zipfile.ZipFile(io.BytesIO(self.backup())) as z:
            everything = b"".join(z.read(n) for n in z.namelist())
            rows = list(csv.reader(io.StringIO(z.read("Students.csv").decode("utf-8-sig"))))
        self.assertNotIn(b"SECRETHASH", everything)
        self.assertNotIn(f"{self.school_b.pk}-1-user@fill.example".encode(), everything)
        self.assertEqual((len(rows), rows[1][rows[0].index("Name")]), (3, "ñ1name"))

    def test_text_that_looks_like_a_formula_is_not_run_by_excel(self):
        self.assertEqual([backup._cell(v) for v in ("=1+1", "@SUM(A1)", "-cmd", "+63 912 345 6789", "Ana", -5)], ["'=1+1", "'@SUM(A1)", "'-cmd", "+63 912 345 6789", "Ana", -5])


class RestoreTests(ManageTestCase):
    maxDiff = None

    def gone(self, school):
        self.to_trash(school)
        data = self.backup(school)
        self.assertEqual(self.erase(school).status_code, 204)
        return data

    def test_a_full_school_of_each_product_comes_back_the_same(self):
        fill(self.school_b)
        others = snapshot(self.school_b)
        for product in School.Product.values:
            with self.subTest(product):
                school = School.objects.create(name=f"Full {product}", product=product, plan="Trial", email="o@o.example", phone="(02) 8123 4567", tin="123-456-789", address="1 Main",
                                               barangay="Lahug", city="Cebu", province="Cebu", trial_ends_on=date(2027, 1, 5), last_receipt_no=42, enrollment_year="2026-2027",
                                               registration_open=True, employee_registration_open=True, upgrade_requested_at=OLD)
                School.objects.filter(pk=school.pk).update(created_at=OLD)
                fill(school)
                school.refresh_from_db()
                self.to_trash(school)
                before = snapshot(school)
                self.assertTrue(all(before[1].values()), "every table has rows")
                data = self.backup(school)
                users = list(User.objects.filter(school=school).values_list("pk", flat=True))
                self.assertEqual(self.erase(school).status_code, 204)
                self.assertFalse(User.objects.filter(pk__in=users).exists())
                r = self.restore(data)
                self.assertEqual(r.status_code, 201, r.content)
                back = School.objects.get(name=school.name)
                self.assertIsNone(back.deleted_at)
                after = snapshot(back)
                self.assertEqual(before[0], after[0])
                for label, rows in before[1].items():
                    # The restore itself adds lines to the activity log.
                    self.assertEqual(rows, after[1][label][: len(rows)], label)
                    if label != "accounts.AuditEvent":
                        self.assertEqual(len(rows), len(after[1][label]), label)
                login = r.json()["admin_login"]
                self.assertEqual(login, before[1]["accounts.User"][0]["email"])
                self.assertEqual(self.client_class().post("/api/v1/auth/login/", {"email": login, "password": r.json()["temporary_password"]}, format="json").status_code, 200)
                other = User.objects.filter(school=back).exclude(email=login).first()
                self.assertFalse(other.has_usable_password())
        self.assertEqual(snapshot(self.school_b), others)

    def test_it_never_replaces_a_school_that_exists(self):
        data = self.backup()
        self.assertEqual(self.restore(data).status_code, 400)
        self.to_trash(self.school_a)
        self.assertIn("Trash", self.restore(data).json()["file"])
        self.assertEqual(School.objects.count(), 2)

    def test_a_changed_or_foreign_file_changes_nothing(self):
        data = self.gone(self.school_a)
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
            for n in old.namelist():
                new.writestr(n, old.read(n).replace(b"admin@a.example", b"thief@a.example"))
        empty = io.BytesIO()
        zipfile.ZipFile(empty, "w").close()
        for bad in (out.getvalue(), data[: len(data) // 2], b"not a zip", empty.getvalue()):
            with self.assertLogs("schools.backup", "WARNING"):
                self.assertEqual(self.restore(bad).status_code, 400)
        self.assertFalse(School.objects.filter(name="School A").exists())
        self.assertEqual(self.restore(data).status_code, 201)

    def test_a_file_with_forged_sums_still_gives_no_extra_rights(self):
        data = self.gone(self.school_a)
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
            parts = {n: old.read(n) for n in old.namelist()}
            row = json.loads(parts["restore/accounts.User.jsonl"].splitlines()[0])
            row.update(is_superuser=True, password="x", school_id=self.school_b.pk, role="Accounting admin")
            parts["restore/accounts.User.jsonl"] = json.dumps(row).encode() + b"\n"
            manifest = json.loads(parts["restore/manifest.json"])
            manifest["sha256"]["restore/accounts.User.jsonl"] = sha256(parts["restore/accounts.User.jsonl"]).hexdigest()
            parts["restore/manifest.json"] = json.dumps(manifest).encode()
            parts["restore/manifest.sha256"] = sha256(parts["restore/manifest.json"]).hexdigest().encode()
            for n, d in parts.items():
                new.writestr(n, d)
        self.assertEqual(self.restore(out.getvalue()).status_code, 201)
        user = User.objects.get(email="admin@a.example")
        self.assertEqual((user.is_superuser, user.has_usable_password(), user.school.name, user.groups.count()), (False, False, "School A", 0))

    def test_a_log_in_someone_else_took_is_renamed_and_told(self):
        data = self.gone(self.school_a)
        make_user("admin@a.example", self.school_b, "School admin")
        r = self.restore(data).json()
        self.assertEqual((r["renamed"], r["admin_login"]), ([{"name": "admin", "old": "admin@a.example", "new": "admin-2@a.example"}], "admin-2@a.example"))

    def test_records_of_someone_who_moved_away_get_a_stand_in(self):
        shop = School.objects.create(name="Shop", product="Accounting", plan="Standard")
        fill(shop)
        leaver = User.objects.filter(school=shop).first()
        User.objects.filter(pk=leaver.pk).update(school=self.school_b)  # as the old system allowed
        self.to_trash(shop)
        r = self.restore(self.backup(shop))
        self.assertEqual(r.status_code, 400)  # still there
        with zipfile.ZipFile(io.BytesIO(self.backup(shop))) as z:
            self.assertNotIn(leaver.email.encode(), z.read("restore/accounts.User.jsonl"))
        self.assertEqual(self.erase(shop).status_code, 204)
        self.assertTrue(User.objects.filter(pk=leaver.pk).exists())

    def test_a_user_named_on_kept_records_cannot_move_or_be_deleted(self):
        shop, other = (School.objects.create(name=n, product="Accounting", plan="Standard") for n in ("Shop", "Shop 2"))
        fill(shop)
        user = User.objects.filter(school=shop).first()
        url = f"/api/v1/users/{user.pk}/"
        self.assertEqual(self.client.patch(url, {"school": other.pk}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(self.client.patch(url, {"school": shop.pk, "name": "Same School"}, format="json").status_code, 200)
