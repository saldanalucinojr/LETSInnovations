from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from academics.models import SchoolYear
from accounts.models import AuditEvent
from accounts.tests import ApiTestCase, make_user, sign_in_as

from .models import SchoolAnnouncement, SchoolAnnouncementRead

URL = "/api/v1/school/announcements/"
NOTICES = "/api/v1/school-notices/"
EVERYONE = {"for_teachers": True, "for_office": True, "for_students": True, "for_parents": True}


class SchoolAnnouncementTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.people = {role: make_user(f"{role.lower()}@a.example", self.school_a, role) for role in ("Teacher", "Registrar", "Cashier", "Student", "Parent")}
        sign_in_as(self.client, self.admin_a)

    def body(self, **over):
        return {"kind": "general", "title": "Hello", "message": "News", "important": False, **EVERYONE, "show_until": str(self.day(3)), **over}

    def day(self, n):
        return self.today + timedelta(days=n)

    def post(self, **over):
        r = self.client.post(URL, self.body(**over), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()[0]

    def as_user(self, user):
        client = APIClient()
        sign_in_as(client, user)
        return client

    def seen(self, role, query=""):
        r = self.as_user(self.people[role]).get(NOTICES + query)
        self.assertEqual(r.status_code, 200, r.content)
        return [n["title"] for n in r.json()]

    def test_only_the_chosen_groups_get_it(self):
        nobody = dict.fromkeys(EVERYONE, False)
        for field, wanted in (("for_teachers", {"Teacher"}), ("for_office", {"Registrar", "Cashier"}), ("for_students", {"Student"}), ("for_parents", {"Parent"})):
            SchoolAnnouncement.objects.all().delete()
            a = self.post(**{**nobody, field: True})
            for role in self.people:
                for query in ("", "?past"):
                    self.assertEqual(self.seen(role, query), ["Hello"] if role in wanted else [], (field, role, query))
                code = self.as_user(self.people[role]).post(f"{NOTICES}{a['id']}/read/").status_code
                self.assertEqual(code, 204 if role in wanted else 404, (field, role))
        self.assertEqual(self.client.post(URL, self.body(**nobody), format="json").status_code, 400)

    def test_another_school_never_reads_or_changes_it(self):
        a = self.post()
        for role in self.people:
            other = self.as_user(make_user(f"{role.lower()}@b.example", self.school_b, role))
            self.assertEqual(other.get(NOTICES + "?past").json(), [])
            self.assertEqual(other.post(f"{NOTICES}{a['id']}/read/").status_code, 404)
        admin_b = self.as_user(make_user("boss@b.example", self.school_b, "School admin"))
        self.assertEqual(admin_b.get(URL).json(), [])
        for method, url in (("put", f"{URL}{a['id']}/"), ("delete", f"{URL}{a['id']}/"), ("post", f"{URL}{a['id']}/end/")):
            self.assertEqual(getattr(admin_b, method)(url, self.body(title="Taken"), format="json").status_code, 404, (method, url))
        # A school named in the request changes nothing: it always comes from the account.
        self.assertEqual(admin_b.post(URL, self.body(title="Mine", school=self.school_a.pk), format="json").status_code, 201)
        self.assertEqual(self.seen("Teacher"), ["Hello"])

    def test_only_the_school_admin_writes(self):
        a = self.post()
        for user in (*self.people.values(), self.super_admin):
            client = self.as_user(user)
            for method, url in (("get", URL), ("post", URL), ("put", f"{URL}{a['id']}/"), ("delete", f"{URL}{a['id']}/"), ("post", f"{URL}{a['id']}/end/")):
                self.assertEqual(getattr(client, method)(url, self.body(), format="json").status_code, 403, (user.email, method, url))
        self.assertEqual(SchoolAnnouncement.objects.count(), 1)

    def test_past_ones_of_this_school_year_stay_on_the_page_only(self):
        old, ended, _ = self.post(title="Old"), self.post(title="Ended"), self.post(title="Now")
        SchoolAnnouncement.objects.filter(pk=old["id"]).update(show_until=self.day(-1))
        self.assertEqual(self.client.post(f"{URL}{ended['id']}/end/").status_code, 200)
        self.assertEqual(self.seen("Parent"), ["Now"])
        self.assertEqual(self.seen("Parent", "?past"), ["Now", "Ended", "Old"])
        for a in (old, ended):
            self.assertEqual(self.client.put(f"{URL}{a['id']}/", self.body(), format="json").status_code, 400)
        # The year they belong to closed and a new one began. What still shows stays.
        SchoolYear.objects.create(school=self.school_a, name="2025-2026", is_closed=True, closed_at=timezone.now())
        SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        self.assertEqual(self.seen("Parent", "?past"), ["Now"])

    def test_closing_the_current_year_does_not_hide_its_announcements_yet(self):
        a = self.post()
        SchoolAnnouncement.objects.filter(pk=a["id"]).update(show_until=self.day(-1))
        SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True, is_closed=True, closed_at=timezone.now())
        self.assertEqual(self.seen("Student", "?past"), ["Hello"])

    def test_reads_are_counted_per_chosen_group_without_names(self):
        a = self.post(for_parents=False)
        gone = make_user("gone@a.example", self.school_a, "Student")
        for user in (self.people["Student"], self.people["Student"], self.people["Cashier"], gone):
            self.assertEqual(self.as_user(user).post(f"{NOTICES}{a['id']}/read/").status_code, 204)
        type(gone).objects.filter(pk=gone.pk).update(status="Suspended")
        r = self.client.get(URL)
        self.assertEqual([(g["name"], g["read"], g["people"]) for g in r.json()[0]["readers"]], [("Teachers", 0, 1), ("Registrar and Cashier", 1, 2), ("Students", 1, 1)])
        self.assertNotIn("a.example", r.content.decode())

    def test_an_edit_keeps_the_read_marks_unless_told_to_notify_again(self):
        a = self.post()
        teacher = self.as_user(self.people["Teacher"])
        teacher.post(f"{NOTICES}{a['id']}/read/")
        for again, read in ((False, True), (True, False)):
            r = self.client.put(f"{URL}{a['id']}/", self.body(title="Moved", notify_again=again), format="json")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual([(n["title"], n["read"]) for n in teacher.get(NOTICES).json()], [("Moved", read)])

    def test_changes_go_into_the_log_of_the_school(self):
        a = self.post()
        self.client.put(f"{URL}{a['id']}/", self.body(), format="json")
        self.client.post(f"{URL}{a['id']}/end/")
        self.as_user(self.people["Teacher"]).post(f"{NOTICES}{a['id']}/read/")
        self.assertEqual(self.client.delete(f"{URL}{a['id']}/").json(), [])
        self.assertFalse(SchoolAnnouncementRead.objects.exists())
        self.assertEqual(list(AuditEvent.objects.filter(school=self.school_a, text__startswith="Announcement").order_by("id").values_list("text", flat=True)),
                         [f"Announcement {what}: Hello" for what in ("posted", "edited", "ended", "deleted")])

    def test_what_is_written_is_checked(self):
        event = self.body(kind="event", first_day=str(self.day(1)), start_time="08:00", end_time="10:00")
        off = self.body(kind="no_classes", first_day=str(self.day(1)))
        bad = [self.body(title=" "), self.body(message=""), self.body(kind="maintenance"), self.body(message="x" * 2001), self.body(show_until=str(self.day(-1))),
               {**event, "first_day": None}, {**event, "start_time": None}, {**event, "end_time": "08:00"}, {**event, "last_day": str(self.day(0))},
               {**event, "first_day": str(self.day(9))}, {**off, "first_day": None}, {**off, "last_day": str(self.day(0))}]
        for body in bad:
            self.assertEqual(self.client.post(URL, body, format="json").status_code, 400, body)
        a = self.post(**event)
        self.assertEqual((a["last_day"], a["start_time"]), (str(self.day(1)), "08:00:00"))
        self.assertEqual(self.post(**{**event, "last_day": str(self.day(2)), "end_time": "07:00"})["end_time"], "07:00:00")  # ends on another day
        self.assertIsNone(self.post(**{**off, "start_time": "08:00"})["start_time"])
        self.assertIsNone(self.post(**{**event, "kind": "reminder"})["first_day"])
