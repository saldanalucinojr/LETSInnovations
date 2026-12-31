from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditEvent
from accounts.tests import ApiTestCase, make_user, sign_in_as
from schools.models import School

from .models import Announcement, AnnouncementRead

URL = "/api/v1/announcements/"
NOTICES = "/api/v1/notices/"


class AnnouncementTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        sign_in_as(self.client, self.super_admin)
        self.today = timezone.localdate()
        self.shop = School.objects.create(name="Books", product=School.Product.ACCOUNTING)
        self.demo = School.objects.create(name="Demo Academy", product=School.Product.ACCOUNTING, is_demo=True)
        self.finance = make_user("finance@shop.example", self.shop, "Finance officer")
        self.teacher = make_user("teach@a.example", self.school_a, "Teacher")

    def body(self, **over):
        return {"kind": "general", "title": "Hello", "message": "News for you", "important": False, "show_until": str(self.today + timedelta(days=3)), **over}

    def maintenance(self, starts=24, ends=26, **over):
        now = timezone.now()
        return self.body(kind="maintenance", starts_at=(now + timedelta(hours=starts)).isoformat(), ends_at=(now + timedelta(hours=ends)).isoformat(), **over)

    def post(self, **over):
        r = self.client.post(URL, self.body(**over), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()[0]

    def as_user(self, user):
        client = APIClient()
        sign_in_as(client, user)
        return client

    def notices(self, user):
        r = self.as_user(user).get(NOTICES)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_staff_of_both_products_get_it_and_nobody_else(self):
        self.post()
        staff = [self.admin_a, self.teacher, self.finance, make_user("till@a.example", self.school_a, "Cashier"), make_user("regi@a.example", self.school_a, "Registrar"),
                 make_user("boss@shop.example", self.shop, "Accounting admin")]
        for user in staff:
            self.assertEqual([n["title"] for n in self.notices(user)], ["Hello"], user.email)
        others = [make_user("s@a.example", self.school_a, "Student"), make_user("p@a.example", self.school_a, "Parent"),
                  make_user("pay@shop.example", self.shop, "Payer"), make_user("emp@shop.example", self.shop, "Employee")]
        for user in others:
            self.assertEqual(self.as_user(user).get(NOTICES).status_code, 403, user.email)
        self.assertEqual(self.notices(make_user("demo-boss", self.demo, "Accounting admin")), [])

    def test_a_locked_trial_still_gets_it(self):
        School.objects.filter(pk=self.shop.pk).update(plan=School.Plan.TRIAL, trial_ends_on=self.today - timedelta(days=1))
        self.assertTrue(School.objects.get(pk=self.shop.pk).trial_over)
        self.post()
        self.assertEqual(len(self.notices(self.finance)), 1)

    def test_only_the_super_admin_writes(self):
        a = self.post()
        for user in (self.admin_a, self.finance):
            client = self.as_user(user)
            for method, url in (("get", URL), ("post", URL), ("put", f"{URL}{a['id']}/"), ("delete", f"{URL}{a['id']}/"), ("post", f"{URL}{a['id']}/end/"), ("get", f"{URL}{a['id']}/readers/")):
                self.assertEqual(getattr(client, method)(url, self.body(), format="json").status_code, 403, (user.email, method, url))
        self.assertEqual(Announcement.objects.count(), 1)

    def test_a_read_mark_is_personal(self):
        a = self.post()
        for _ in range(2):  # twice is still one
            self.assertEqual(self.as_user(self.teacher).post(f"{NOTICES}{a['id']}/read/").status_code, 204)
        self.assertEqual([self.notices(u)[0]["read"] for u in (self.teacher, self.admin_a)], [True, False])

    def test_reads_are_counted_per_school_without_demo_or_suspended_staff(self):
        a = self.post()
        gone = make_user("gone@a.example", self.school_a, "Cashier")
        for user in (self.teacher, gone):
            self.as_user(user).post(f"{NOTICES}{a['id']}/read/")
        type(gone).objects.filter(pk=gone.pk).update(status="Suspended")
        make_user("demo-boss", self.demo, "Accounting admin")
        mine = self.client.get(URL).json()[0]
        self.assertEqual((mine["read_count"], mine["staff_count"]), (1, 3))
        rows = self.client.get(f"{URL}{a['id']}/readers/").json()
        self.assertEqual([(r["name"], r["read"], r["staff"]) for r in rows], [("Books", 0, 1), ("School A", 1, 2)])
        self.assertNotIn("teach", str(rows))

    def test_it_leaves_after_its_last_day_or_when_ended(self):
        a, b = self.post(title="Old"), self.post(title="Ended")
        Announcement.objects.filter(pk=a["id"]).update(show_until=self.today - timedelta(days=1))
        self.assertEqual(self.client.post(f"{URL}{b['id']}/end/").status_code, 200)
        self.assertEqual(self.notices(self.teacher), [])
        self.assertEqual([x["showing"] for x in self.client.get(URL).json()], [False, False])
        for x in (a, b):
            self.assertEqual(self.client.put(f"{URL}{x['id']}/", self.body(), format="json").status_code, 400)
        self.post(title="Today", show_until=str(self.today))
        self.assertEqual(len(self.notices(self.teacher)), 1)

    def test_an_edit_keeps_the_read_marks_unless_told_to_notify_again(self):
        a = self.post()
        self.as_user(self.teacher).post(f"{NOTICES}{a['id']}/read/")
        for again, read in ((False, True), (True, False)):
            r = self.client.put(f"{URL}{a['id']}/", self.body(title="Moved", notify_again=again), format="json")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual([(n["title"], n["read"]) for n in self.notices(self.teacher)], [("Moved", read)])
        self.assertTrue(AuditEvent.objects.filter(text="Announcement edited and sent again: Moved").exists())

    def test_delete_takes_the_read_marks_too(self):
        a = self.post()
        self.as_user(self.teacher).post(f"{NOTICES}{a['id']}/read/")
        self.assertEqual(self.client.delete(f"{URL}{a['id']}/").json(), [])
        self.assertFalse(AnnouncementRead.objects.exists())

    def test_what_is_written_is_checked(self):
        no_time = self.maintenance()
        del no_time["ends_at"]
        for bad in (self.body(title=" "), self.body(message=""), self.body(kind="x"), self.body(title="x" * 121), self.body(message="x" * 2001),
                    self.body(show_until=str(self.today - timedelta(days=1))), no_time, self.maintenance(ends=20), self.maintenance(starts=24 * 9, ends=24 * 10)):
            self.assertEqual(self.client.post(URL, bad, format="json").status_code, 400, bad)
        self.assertEqual(self.client.post(URL, self.maintenance(), format="json").status_code, 201)
        self.assertIsNotNone(self.notices(self.finance)[0]["starts_at"])
        self.client.post(URL, {**self.maintenance(), "kind": "feature"}, format="json")
        self.assertIsNone(self.notices(self.finance)[0]["starts_at"])
