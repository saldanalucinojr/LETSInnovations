from datetime import UTC, date, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.db import DatabaseError
from django.test import RequestFactory, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounting.models import Customer
from accounts.models import User
from accounts.tests import PASSWORD, ApiTestCase, make_user, sign_in_as
from cashier.models import Student
from files.models import SchoolFile
from schools.models import School

from . import selectors, services
from .models import DailyCount, SiteVisit

URL = "/api/v1/platform-reports/"


class ReportTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        sign_in_as(self.client, self.super_admin)
        self.shop = School.objects.create(name="Books", product=School.Product.ACCOUNTING)
        self.demo = School.objects.create(name="Demo Academy", product=School.Product.ACCOUNTING, is_demo=True)
        self.gone = School.objects.create(name="Gone", deleted_at=timezone.now())
        Student.objects.create(school=self.school_a, student_no="123456789012", name="Cruz, Ana")
        for school in (self.shop, self.demo):
            Customer.objects.create(school=school, kind=Customer.Kind.STUDENT, code=f"S-{school.pk}", name="Lim, Bo")
        make_user("demo-admin", self.demo, "Accounting admin")
        make_user("gone@x.example", self.gone, "Teacher")

    def report(self, name, **params):
        r = self.client.get(f"{URL}{name}/", params)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_schools_leave_out_demos_and_the_trash_and_filter_by_product(self):
        found = self.report("schools")["schools"]
        self.assertEqual([s["name"] for s in found], ["Books", "School A", "School B"])
        self.assertEqual({s["name"]: s["students"] for s in found}, {"Books": 1, "School A": 1, "School B": 0})
        self.assertEqual([s["name"] for s in self.report("schools", product="Accounting")["schools"]], ["Books"])

    def test_users_are_counted_and_only_quiet_staff_are_named(self):
        now = timezone.now()
        make_user("pupil@a.example", self.school_a, "Student")
        busy = make_user("busy@a.example", self.school_a, "Teacher")
        old = make_user("old@a.example", self.school_a, "Cashier")
        User.objects.filter(pk=busy.pk).update(last_seen=now - timedelta(days=10))
        User.objects.filter(pk=old.pk).update(last_seen=now - timedelta(days=40))
        r = self.report("users")
        self.assertEqual([r[k] for k in ("total", "active_7", "active_30", "quiet", "never")], [4, 0, 1, 1, 2])
        self.assertEqual({u["name"] for u in r["inactive_staff"]}, {"admin", "old"})
        self.assertEqual(sum(p["count"] for p in r["trends"]["series"][0]["points"]), 4)

    def test_accounts_made_before_the_date_was_kept_are_not_new(self):
        User.objects.update(created_at=None)
        r = self.report("users")
        self.assertEqual((r["total"], sum(p["count"] for p in r["trends"]["series"][0]["points"])), (1, 0))

    def test_the_period_is_in_days_or_months_and_is_checked(self):
        t = self.report("analytics", start="2026-01-15", end="2026-06-10")["trends"]
        self.assertEqual((t["unit"], [p["start"] for p in t["series"][0]["points"]][:2], len(t["series"][0]["points"])), ("month", ["2026-01-01", "2026-02-01"], 6))
        self.assertEqual(len(self.report("analytics")["trends"]["series"][0]["points"]), 30)
        for bad in ({"start": "2026-02-01", "end": "2026-01-01"}, {"start": "2000-01-01", "end": "2026-01-01"}, {"product": "Nope"}, {"start": "x"}):
            self.assertEqual(self.client.get(f"{URL}analytics/", bad).status_code, 400, bad)

    def test_a_day_is_a_philippine_day(self):
        student = Student.objects.get(school=self.school_a)
        # 17:00 UTC on the 1st is 01:00 on the 2nd in Manila.
        Student.objects.filter(pk=student.pk).update(created_at=datetime(2026, 3, 1, 17, tzinfo=UTC))
        points = {p["start"]: p["count"] for p in self.report("schools", start="2026-03-01", end="2026-03-02")["trends"]["series"][1]["points"]}
        self.assertEqual(points, {"2026-03-01": 0, "2026-03-02": 1})

    def test_database_shares_the_space_and_warns(self):
        SchoolFile.objects.create(school=self.school_a, name="a.pdf", size=3000, data=b"x" * 3000)
        SchoolFile.objects.create(school=self.gone, name="b.pdf", size=1000, data=b"x" * 1000)
        with override_settings(DATABASE_LIMIT_MB=1, DATABASE_EXPIRES_ON=timezone.localdate() + timedelta(days=30)):
            r = self.report("database")
        self.assertEqual((r["nearly_full"], r["expires_soon"], r["days_left"]), (True, True, 30))
        rows = {s["name"]: s for s in r["schools"]}
        self.assertNotIn("Demo Academy", rows)
        self.assertGreater(r["demo"], 0)
        self.assertTrue(rows["Gone"]["trashed"])
        self.assertAlmostEqual(rows["School A"]["files"] / rows["Gone"]["files"], 3, delta=0.01)
        self.assertEqual(r["records"] + r["files"] + r["demo"] + r["system"], r["size"])
        with override_settings(DATABASE_LIMIT_MB=100000, DATABASE_EXPIRES_ON=None):
            h = self.report("database/health")
        self.assertEqual((h["nearly_full"], h["expires_soon"], h["days_left"]), (False, False, None))

    def test_only_the_super_admin_reads_them(self):
        for user in (self.admin_a, make_user("boss@shop.example", self.shop, "Accounting admin")):
            client = APIClient()
            sign_in_as(client, user)
            for name in ("schools", "users", "analytics", "database", "database/health"):
                self.assertEqual(client.get(f"{URL}{name}/").status_code, 403)


class CountTests(ApiTestCase):
    def test_log_ins_are_counted_per_school_but_not_the_super_admin_or_a_wrong_password(self):
        for email, password in ((self.admin_a.email, PASSWORD), (self.admin_a.email, PASSWORD), (self.admin_a.email, "wrong"), (self.super_admin.email, PASSWORD)):
            APIClient().post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")
        row = DailyCount.objects.get()
        self.assertEqual((row.kind, row.school, row.count, row.date), ("login", self.school_a, 2, timezone.localdate()))

    def test_a_failed_count_does_not_stop_a_log_in(self):
        with mock.patch.object(DailyCount.objects, "get_or_create", side_effect=DatabaseError), self.assertLogs("insights.services", "ERROR"):
            r = self.client.post("/api/v1/auth/login/", {"email": self.admin_a.email, "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_a_demo_is_counted_once(self):
        for role in ("admin", "finance"):
            self.assertEqual(self.client.post("/api/v1/auth/demo/", {"role": role}, format="json").status_code, 200)
        self.assertEqual([(c.kind, c.count) for c in DailyCount.objects.all()], [("demo", 1)])

    def test_an_error_keeps_its_address_pattern_and_type_only(self):
        sign_in_as(self.client, self.super_admin)
        self.client.raise_request_exception = False
        with mock.patch.object(selectors, "database_health", side_effect=ValueError("Ana Cruz")), self.assertLogs("django.request", "ERROR"):
            for _ in range(2):
                self.assertEqual(self.client.get(f"{URL}database/health/?name=secret").status_code, 500)
        row = DailyCount.objects.get()
        self.assertEqual((row.address, row.error, row.count, row.school), ("GET /api/v1/platform-reports/database/health/", "ValueError", 2, None))

    def test_an_error_before_any_address_is_matched_is_counted_too(self):
        services.count_error(None, request=RequestFactory().get("/x"))
        self.assertEqual(DailyCount.objects.get().address, "")

    def test_counts_older_than_a_year_go(self):
        DailyCount.objects.create(date=date(2020, 1, 1), kind="demo", count=5)
        services.count("demo")
        self.assertEqual([c.count for c in DailyCount.objects.all()], [1])


class VisitTests(ApiTestCase):
    def open_page(self, page, browser="Mozilla", address="1.1.1.1"):
        return APIClient().post("/api/v1/visits/", {"page": page}, format="json", HTTP_USER_AGENT=browser, REMOTE_ADDR=address)

    def report(self, user):
        sign_in_as(self.client, user)
        return self.client.get("/api/v1/platform-reports/visits/")

    def test_visitors_and_views_are_counted_without_keeping_the_address(self):
        cache.clear()
        for page, address in (("index", "1.1.1.1"), ("index", "1.1.1.1"), ("terms", "1.1.1.1"), ("index", "2.2.2.2")):
            self.assertEqual(self.open_page(page, address=address).status_code, 204)
        self.assertEqual(self.open_page("index", browser="Googlebot/2.1", address="3.3.3.3").status_code, 204)
        self.assertEqual(self.open_page("admin").status_code, 400)
        data = self.report(self.super_admin).json()
        self.assertEqual(len(data["days"]), 30)
        self.assertEqual((data["days"][-1]["visitors"], data["days"][-1]["views"]), (2, 4))
        self.assertEqual(data["pages"], [{"name": "Home", "visitors": 2, "views": 3}, {"name": "Terms and Privacy", "visitors": 1, "views": 1}])
        self.assertFalse(SiteVisit.objects.filter(visitor__contains="1.1.1.1").exists())

    def test_only_the_super_admin_reads_it(self):
        self.assertEqual(self.report(self.admin_a).status_code, 403)
