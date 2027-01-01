from datetime import date
from unittest import mock

from rest_framework.test import APIClient

from accounts import tests as base
from academics.models import Grade, Section, SectionSubject, SchoolYear, Subject
from cashier.models import Student

BASE = "/api/v1/school/academics/"


class AcademicsTestCase(base.ApiTestCase):
    def setUp(self):
        # The tests use fixed school years; pin "today" so they keep passing in later years.
        clock = mock.patch("academics.serializers.timezone.localdate", return_value=date(2025, 1, 1))
        self.today = clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        self.teacher_a = base.make_user("t@a.example", self.school_a, "Teacher")
        self.teacher_b = base.make_user("t@b.example", self.school_b, "Teacher")
        self.admin_b = base.make_user("admin@b.example", self.school_b, "School admin")
        base.sign_in_as(self.client, self.admin_a)
        self.client_b = APIClient()
        base.sign_in_as(self.client_b, self.admin_b)

    def post(self, path, body, client=None):
        return (client or self.client).post(BASE + path, body, format="json")

    def close(self, client=None):
        """Close the school's current year, if it has one, so that the next can be added."""
        client = client or self.client
        for y in client.get(BASE).json()["years"]:
            if y["is_current"]:
                self.post(f"years/{y['id']}/close/", {}, client)

    def year(self, name="2026-2027", client=None):
        self.close(client)
        return self.post("years/", {"name": name}, client).json()["id"]


class YearTests(AcademicsTestCase):
    def test_no_past_school_year_and_no_duplicate(self):
        old = self.post("years/", {"name": "2025-2026"}).json()["id"]
        self.today.return_value = date(2026, 12, 23)
        self.assertIn("name", self.post("years/", {"name": "2024-2025"}).json())
        self.close()
        self.assertEqual(self.post("years/", {"name": "2026-2027"}).status_code, 201)
        self.assertIn("name", self.post("years/", {"name": "2026 - 2027"}).json())  # same year, typed differently
        url = f"{BASE}years/{old}/"
        self.assertEqual(self.client.patch(url, {"name": "2025-2026"}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"name": "2026-2027"}, format="json").status_code, 400)

    def test_a_school_that_joins_in_the_middle_adds_the_year_that_still_runs(self):
        self.today.return_value = date(2027, 8, 1)
        self.assertIn("name", self.post("years/", {"name": "2026-2027"}).json())
        self.today.return_value = date(2027, 7, 31)
        self.assertEqual(self.post("years/", {"name": "2025-2026"}).status_code, 400)
        self.assertEqual(self.post("years/", {"name": "2026-2027"}).status_code, 201)

    def test_school_year_must_be_two_years_in_a_row(self):
        for bad in ("2026", "2026-2028", "2027-2026", "1999-2000", "SY 2026-2027", "abcd-efgh"):
            self.assertIn("name", self.post("years/", {"name": bad}).json(), bad)
        self.assertEqual(self.post("years/", {"name": "2026 – 2027"}).json()["name"], "2026-2027")

    def current(self):
        return list(SchoolYear.objects.filter(school=self.school_a, is_current=True).values_list("name", "is_closed"))

    def test_the_next_year_waits_until_the_current_one_is_closed(self):
        a = self.year("2026-2027")
        self.assertEqual(self.current(), [("2026-2027", False)])
        r = self.post("years/", {"name": "2027-2028"})
        self.assertEqual((r.status_code, r.json()["detail"]), (400, "Close SY 2026-2027 before adding the next school year."))
        self.assertEqual(self.post(f"years/{a}/close/", {}).status_code, 200)
        self.assertEqual(self.client.delete(f"{BASE}years/{a}/close/").status_code, 200)  # reopened
        self.assertEqual(self.post("years/", {"name": "2027-2028"}).status_code, 400)
        self.post(f"years/{a}/close/", {})
        b = self.post("years/", {"name": "2027-2028"}).json()
        self.assertEqual((b["is_current"], self.current()), (True, [("2027-2028", False)]))
        for url in (f"years/{a}/close/",):  # an older year can be neither closed nor reopened
            self.assertEqual(self.post(url, {}).status_code, 400)
            self.assertEqual(self.client.delete(f"{BASE}{url}").status_code, 400)
        self.client.patch(f"{BASE}years/{a}/", {"is_current": True}, format="json")  # no way around it
        self.assertEqual(self.current(), [("2027-2028", False)])
        self.assertEqual(self.client.delete(f"{BASE}years/{b['id']}/").status_code, 204)  # added by mistake
        self.assertEqual(self.current(), [("2026-2027", True)])

    def test_only_this_schools_admin_closes_a_year(self):
        a = self.year()
        self.assertEqual(self.post(f"years/{a}/close/", {}, self.client_b).status_code, 404)
        self.assertEqual(self.client_b.delete(f"{BASE}years/{a}/close/").status_code, 404)
        self.assertEqual(self.current(), [("2026-2027", False)])

    def test_closing_moves_on_to_a_year_added_before_closing_existed(self):
        a = self.year()
        SchoolYear.objects.create(school=self.school_a, name="2027-2028")
        self.post(f"years/{a}/close/", {})
        self.assertEqual(self.current(), [("2027-2028", False)])

    def test_duplicate_name_refused_but_other_school_may_reuse_it(self):
        self.year()
        self.assertEqual(self.post("years/", {"name": "2026-2027"}).status_code, 400)
        self.assertEqual(self.post("years/", {"name": "2026-2027"}, self.client_b).status_code, 201)

    def test_year_with_sections_cannot_be_deleted(self):
        y = self.year()
        self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose"})
        self.assertEqual(self.client.delete(f"{BASE}years/{y}/").status_code, 400)
        Section.objects.all().delete()
        self.assertEqual(self.client.delete(f"{BASE}years/{y}/").status_code, 204)


class SectionTests(AcademicsTestCase):
    def test_section_with_adviser_and_subjects(self):
        y = self.year()
        s = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose", "adviser": self.teacher_a.pk})
        self.assertEqual((s.status_code, s.json()["adviser_name"]), (201, self.teacher_a.name))
        sid = s.json()["id"]
        sub = self.post("subjects/", {"name": "Math"}).json()["id"]
        link = self.post("section-subjects/", {"section": sid, "subject": sub, "teacher": self.teacher_a.pk})
        self.assertEqual((link.status_code, link.json()["subject_name"]), (201, "Math"))
        self.assertEqual(self.post("section-subjects/", {"section": sid, "subject": sub}).status_code, 400)  # already in
        body = self.client.get(BASE).json()
        self.assertEqual(body["sections"][0]["subjects"][0]["teacher_name"], self.teacher_a.name)
        self.assertEqual(self.client.patch(f"{BASE}section-subjects/{link.json()['id']}/", {"teacher": None}, format="json").json()["teacher"], None)

    def test_duplicate_section_refused(self):
        y = self.year()
        self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose"})
        self.assertEqual(self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "rose"}).status_code, 400)
        self.assertEqual(self.post("sections/", {"school_year": y, "grade_level": "Grade 2", "name": "Rose"}).status_code, 201)

    def test_adviser_must_be_a_teacher_of_this_school(self):
        y = self.year()
        for bad in (self.teacher_b.pk, self.admin_a.pk):
            self.assertEqual(self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "X", "adviser": bad}).status_code, 400)

    def test_removing_a_teacher_leaves_the_section_unassigned(self):
        y = self.year()
        sid = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose", "adviser": self.teacher_a.pk}).json()["id"]
        self.teacher_a.delete()
        self.assertIsNone(Section.objects.get(pk=sid).adviser)

    def test_deleting_a_section_or_subject_clears_the_links(self):
        y = self.year()
        sid = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose"}).json()["id"]
        sub = self.post("subjects/", {"name": "Math"}).json()["id"]
        self.post("section-subjects/", {"section": sid, "subject": sub})
        self.assertEqual(self.client.delete(f"{BASE}subjects/{sub}/").status_code, 204)
        self.assertEqual(SectionSubject.objects.count(), 0)
        self.assertEqual(self.client.delete(f"{BASE}sections/{sid}/").status_code, 204)


class IsolationTests(AcademicsTestCase):
    def test_other_school_cannot_read_or_change_anything(self):
        y = self.year()
        sid = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose"}).json()["id"]
        sub = self.post("subjects/", {"name": "Math"}).json()["id"]
        body = self.client_b.get(BASE).json()
        self.assertEqual((body["years"], body["sections"], body["subjects"]), ([], [], []))
        for method, path in (("patch", f"years/{y}/"), ("delete", f"years/{y}/"), ("patch", f"sections/{sid}/"), ("delete", f"sections/{sid}/"),
                             ("patch", f"subjects/{sub}/"), ("delete", f"subjects/{sub}/")):
            self.assertEqual(getattr(self.client_b, method)(BASE + path, {"name": "x"}, format="json").status_code, 404, path)
        self.assertEqual(self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Mine"}, self.client_b).status_code, 404)
        yb = self.year("2026-2027", self.client_b)
        self.assertEqual(self.post("section-subjects/", {"section": sid, "subject": sub}, self.client_b).status_code, 404)
        self.assertEqual(Section.objects.filter(school=self.school_b).count(), 0)
        self.assertTrue(yb)

    def test_only_the_school_admin_may_use_it(self):
        for role in ("Teacher", "Cashier", "Registrar"):
            c = APIClient()
            base.sign_in_as(c, base.make_user(f"{role}@a.example", self.school_a, role))
            self.assertEqual(c.get(BASE).status_code, 403, role)
            self.assertEqual(c.post(BASE + "years/", {"name": "2030"}, format="json").status_code, 403, role)


class TimetableTests(AcademicsTestCase):
    def setUp(self):
        super().setUp()
        from cashier.models import Student
        self.Student = Student
        y = self.year()
        self.s1 = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose"}).json()["id"]
        self.s2 = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Lily"}).json()["id"]
        self.math = self.post("subjects/", {"name": "Math"}).json()["id"]
        self.sci = self.post("subjects/", {"name": "Science"}).json()["id"]
        self.l1 = self.post("section-subjects/", {"section": self.s1, "subject": self.math, "teacher": self.teacher_a.pk}).json()["id"]
        self.l1b = self.post("section-subjects/", {"section": self.s1, "subject": self.sci}).json()["id"]
        self.l2 = self.post("section-subjects/", {"section": self.s2, "subject": self.math, "teacher": self.teacher_a.pk}).json()["id"]

    def test_student_sees_only_their_own_section_subjects(self):
        def signed_in(email, school, section):
            user = base.make_user(email, school, "Student")
            self.Student.objects.create(school=school, user=user, student_no=email, name=email, grade="Grade 1", section_id=section)
            client = APIClient()
            base.sign_in_as(client, user)
            return client.get("/api/v1/portal/student/subjects/")

        self.slot(self.l1, day=2, start="08:00", end="09:00")
        r = signed_in("kid@a.example", self.school_a, self.s1)
        self.assertEqual((r.status_code, r.json()["section"]), (200, "Grade 1 Rose"))
        self.assertEqual(r.json()["subjects"], [{"subject_name": "Math", "teacher_name": self.teacher_a.name, "periods": [{"day": 2, "start_time": "08:00", "end_time": "09:00"}]},
                                                {"subject_name": "Science", "teacher_name": None, "periods": []}])
        self.assertEqual(signed_in("kid@b.example", self.school_b, None).json(), {"section": None, "adviser": None, "subjects": []})
        self.assertEqual(self.client.get("/api/v1/portal/student/subjects/").status_code, 403)

    def test_student_sees_only_their_own_grades(self):
        def make(email, school, section):
            user = base.make_user(email, school, "Student")
            student = self.Student.objects.create(school=school, user=user, student_no=email, name=email, grade="Grade 1", section_id=section)
            client = APIClient()
            base.sign_in_as(client, user)
            return student, client

        kid, client = make("kid@a.example", self.school_a, self.s1)
        other, _ = make("other@a.example", self.school_a, self.s1)
        _, client_b = make("kid@b.example", self.school_b, None)
        for student, link, quarter, score in ((kid, self.l1, 1, 90), (kid, self.l2, 4, 80), (other, self.l1, 2, 70)):
            Grade.objects.create(school=self.school_a, student=student, section_subject_id=link, quarter=quarter, score=score)
        url = "/api/v1/portal/student/grades/"
        rows = {s["section"]: {x["subject_name"]: x["grades"] for x in s["subjects"]} for s in client.get(url).json()}
        # every subject of their section, plus the one graded before they moved; nobody else's scores
        self.assertEqual(rows, {"Grade 1 Rose": {"Math": {"1": "90.00"}, "Science": {}}, "Grade 1 Lily": {"Math": {"4": "80.00"}}})
        self.assertEqual(client_b.get(url).json(), [])
        self.assertEqual(self.client.get(url).status_code, 403)

    def slot(self, link, day=0, start="08:00", end="09:00", client=None, **kw):
        return self.post("slots/", {"section_subject": link, "day": day, "start_time": start, "end_time": end, **kw}, client)

    def test_admin_builds_and_edits_the_master_timetable(self):
        r = self.slot(self.l1, room="R1")
        self.assertEqual((r.status_code, r.json()[0]["subject_name"], r.json()[0]["start_time"], r.json()[0]["teacher_name"]), (201, "Math", "08:00", self.teacher_a.name))
        sid = r.json()[0]["id"]
        self.assertEqual(self.client.patch(f"{BASE}slots/{sid}/", {"start_time": "08:30"}, format="json").json()["start_time"], "08:30")
        self.assertEqual(len(self.client.get(BASE).json()["slots"]), 1)
        self.assertEqual(self.client.delete(f"{BASE}slots/{sid}/").status_code, 204)

    def test_one_period_on_several_days_is_all_or_nothing(self):
        body = {"section_subject": self.l1, "days": [0, 4], "start_time": "08:00", "end_time": "09:00"}
        r = self.post("slots/", body)
        self.assertEqual((r.status_code, [s["day"] for s in r.json()]), (201, [0, 4]))
        r = self.post("slots/", {**body, "days": [1, 2, 4]})  # Friday is taken
        self.assertEqual(r.status_code, 400)
        self.assertIn("Friday", str(r.json()))
        self.assertEqual(len(self.client.get(BASE).json()["slots"]), 2)
        self.assertEqual(self.post("slots/", {**body, "days": []}).status_code, 400)

    def test_bad_times_and_clashes_are_refused(self):
        self.assertEqual(self.slot(self.l1, start="09:00", end="08:00").status_code, 400)
        self.assertEqual(self.slot(self.l1, day=7).status_code, 400)
        self.assertEqual(self.slot(self.l1).status_code, 201)
        self.assertEqual(self.slot(self.l1b, start="08:30", end="09:30").status_code, 400)  # same section, overlapping
        self.assertEqual(self.slot(self.l2, start="08:30", end="09:30").status_code, 400)  # same teacher, other section
        self.assertEqual(self.slot(self.l2, start="09:00", end="10:00").status_code, 201)  # back to back is fine

    def test_changing_the_teacher_cannot_double_book_them(self):
        self.slot(self.l1)  # teacher_a, Mon 08:00 in Rose
        t2 = base.make_user("t2@a.example", self.school_a, "Teacher")
        link = self.post("section-subjects/", {"section": self.s2, "subject": self.sci, "teacher": t2.pk}).json()["id"]
        self.assertEqual(self.slot(link).status_code, 201)  # t2, same time, other section: fine
        bad = self.client.patch(f"{BASE}section-subjects/{link}/", {"teacher": self.teacher_a.pk}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.patch(f"{BASE}section-subjects/{link}/", {"teacher": None}, format="json").status_code, 200)

    def test_each_role_sees_only_its_own_schedule(self):
        self.slot(self.l1, day=0)
        self.slot(self.l2, day=1, start="10:00", end="11:00")
        t2 = base.make_user("t2@a.example", self.school_a, "Teacher")
        stu = base.make_user("stu@a.example", self.school_a, "Student")
        par = base.make_user("par@a.example", self.school_a, "Parent")
        mine = self.Student.objects.create(school=self.school_a, student_no="1", name="Kid", user=stu, parent=par, section_id=self.s1)
        self.Student.objects.create(school=self.school_a, student_no="2", name="Other", section_id=self.s2)

        def get(user, path):
            c = APIClient(); base.sign_in_as(c, user); return c.get("/api/v1/portal/" + path)

        days = lambda r: sorted(s["day"] for s in r.json())
        self.assertEqual(days(get(self.teacher_a, "teacher/timetable/")), [0, 1])  # both sections he teaches
        self.assertEqual(get(t2, "teacher/timetable/").json(), [])
        s = get(stu, "student/timetable/").json()
        self.assertEqual((s["section"], [x["day"] for x in s["slots"]]), ("Grade 1 Rose", [0]))
        p = get(par, "children/timetable/").json()
        self.assertEqual([(c["name"], len(c["slots"])) for c in p], [("Kid", 1)])
        # a student with no section sees an empty week, not someone else's
        self.Student.objects.filter(pk=mine.pk).update(section=None)
        self.assertEqual(get(stu, "student/timetable/").json()["slots"], [])
        # a change by the admin shows up on the next read
        self.Student.objects.filter(pk=mine.pk).update(section_id=self.s2)
        self.assertEqual([x["day"] for x in get(stu, "student/timetable/").json()["slots"]], [1])

    def test_other_school_cannot_touch_slots_and_staff_cannot_write(self):
        sid = self.slot(self.l1).json()[0]["id"]
        self.assertEqual(self.client_b.patch(f"{BASE}slots/{sid}/", {"room": "x"}, format="json").status_code, 404)
        self.assertEqual(self.client_b.delete(f"{BASE}slots/{sid}/").status_code, 404)
        self.assertEqual(self.slot(self.l1, day=2, client=self.client_b).status_code, 404)
        c = APIClient(); base.sign_in_as(c, self.teacher_a)
        self.assertEqual(c.post(BASE + "slots/", {}, format="json").status_code, 403)

    def test_student_section_is_set_by_the_school_admin_only(self):
        sid = self.Student.objects.create(school=self.school_a, student_no="9", name="New", grade="Grade 1").pk
        r = self.client.patch(f"/api/v1/school/students/{sid}/", {"section": self.s1}, format="json")
        self.assertEqual((r.status_code, r.json()["section_name"]), (200, "Grade 1 Rose"))
        other = self.post("years/", {"name": "2030-2031"}, self.client_b).json()["id"]
        sec_b = self.post("sections/", {"school_year": other, "grade_level": "Grade 1", "name": "B"}, self.client_b).json()["id"]
        self.assertEqual(self.client.patch(f"/api/v1/school/students/{sid}/", {"section": sec_b}, format="json").status_code, 400)
        reg = APIClient(); base.sign_in_as(reg, base.make_user("reg@a.example", self.school_a, "Registrar"))
        reg.patch(f"/api/v1/portal/registrar/students/{sid}/", {"section": self.s2, "guardian_name": "Mum"}, format="json")
        moved = self.Student.objects.get(pk=sid)
        self.assertEqual((moved.section_id, moved.guardian_name), (self.s1, "Mum"))  # registrar edits details, not the section
        self.assertEqual(reg.get("/api/v1/portal/registrar/sections/").status_code, 404)
        cash = APIClient(); base.sign_in_as(cash, base.make_user("c@a.example", self.school_a, "Cashier"))
        cash.patch(f"/api/v1/cashier/students/{sid}/", {"section": self.s1}, format="json")
        self.assertEqual(self.Student.objects.get(pk=sid).section_id, self.s1)  # cashier cannot move a student


class AdviserTests(AcademicsTestCase):
    def test_a_teacher_advises_one_section_per_school_year(self):
        y = self.year()
        first = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose", "adviser": self.teacher_a.pk})
        self.assertEqual(first.status_code, 201)
        r = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Lily", "adviser": self.teacher_a.pk})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Grade 1 Rose", r.json()["adviser"][0])
        lily = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Lily"}).json()["id"]
        self.assertEqual(self.client.patch(f"{BASE}sections/{lily}/", {"adviser": self.teacher_a.pk}, format="json").status_code, 400)
        # saving the section the teacher already advises is fine, and so is a new school year
        self.assertEqual(self.client.patch(f"{BASE}sections/{first.json()['id']}/", {"name": "Rose A"}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(f"{BASE}sections/{first.json()['id']}/", {"adviser": self.teacher_a.pk}, format="json").status_code, 200)
        y2 = self.year("2027-2028")
        self.assertEqual(self.post("sections/", {"school_year": y2, "grade_level": "Grade 1", "name": "Rose", "adviser": self.teacher_a.pk}).status_code, 201)
        # free the teacher and they can advise another section
        self.client.patch(f"{BASE}sections/{first.json()['id']}/", {"adviser": None}, format="json")
        self.assertEqual(self.client.patch(f"{BASE}sections/{lily}/", {"adviser": self.teacher_a.pk}, format="json").status_code, 200)


class TeacherScopeTests(AcademicsTestCase):
    def setUp(self):
        super().setUp()
        from cashier.models import Student
        y = self.year()
        self.rose = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Rose", "adviser": self.teacher_a.pk}).json()["id"]
        self.lily = self.post("sections/", {"school_year": y, "grade_level": "Grade 1", "name": "Lily"}).json()["id"]
        self.tulip = self.post("sections/", {"school_year": y, "grade_level": "Grade 2", "name": "Tulip"}).json()["id"]
        math = self.post("subjects/", {"name": "Math"}).json()["id"]
        self.link = self.post("section-subjects/", {"section": self.lily, "subject": math, "teacher": self.teacher_a.pk}).json()["id"]
        mk = lambda n, sec: Student.objects.create(school=self.school_a, student_no=n, name=f"Kid {n}", section_id=sec)
        self.k_rose, self.k_lily, self.k_tulip = mk("1", self.rose), mk("2", self.lily), mk("3", self.tulip)
        self.no_section = mk("4", None)
        self.t = APIClient(); base.sign_in_as(self.t, self.teacher_a)

    def test_teacher_sees_advisory_and_subject_sections_only(self):
        rows = {r["name"]: r for r in self.t.get("/api/v1/portal/teacher/students/").json()}
        self.assertEqual(set(rows), {"Kid 1", "Kid 2"})
        self.assertTrue(rows["Kid 1"]["adviser"] and not rows["Kid 2"]["adviser"])
        self.assertEqual(rows["Kid 2"]["subjects"], ["Math"])
        other = APIClient(); base.sign_in_as(other, base.make_user("t3@a.example", self.school_a, "Teacher"))
        self.assertEqual(other.get("/api/v1/portal/teacher/students/").json(), [])

    def test_subject_teacher_enters_and_clears_grades_for_that_section_only(self):
        G = "/api/v1/portal/teacher/grades/"
        put = lambda **kw: self.t.put(G, {"section_subject": self.link, "student": self.k_lily.pk, "quarter": 1, "score": "88.5", **kw}, format="json")
        self.assertEqual(put().status_code, 200)
        self.assertEqual(put(score="91").status_code, 200)  # updates, no duplicate
        body = self.t.get(f"{G}?class={self.link}").json()
        self.assertEqual([(s["name"], s["grades"]) for s in body["students"]], [("Kid 2", {"1": "91.00"})])
        self.assertEqual(put(student=self.k_rose.pk).status_code, 400)  # student of another section (advisory only)
        self.assertEqual(put(score="101").status_code, 400)
        self.assertEqual(put(quarter=5).status_code, 400)
        self.assertEqual(put(score=None).status_code, 200)
        self.assertEqual(self.t.get(f"{G}?class={self.link}").json()["students"][0]["grades"], {})

    def test_adviser_without_the_subject_cannot_grade_and_other_teachers_cannot_either(self):
        G = "/api/v1/portal/teacher/grades/"
        body = {"section_subject": self.link, "student": self.k_lily.pk, "quarter": 1, "score": "80"}
        t2 = APIClient(); base.sign_in_as(t2, base.make_user("t4@a.example", self.school_a, "Teacher"))
        self.assertEqual(t2.put(G, body, format="json").status_code, 400)
        self.assertEqual(t2.get(f"{G}?class={self.link}").status_code, 404)
        self.assertEqual(self.client_b.put(G, body, format="json").status_code, 403)  # a school admin is not a teacher
        classes = self.t.get("/api/v1/portal/teacher/classes/").json()
        self.assertEqual([(c["section_name"], c["subject_name"]) for c in classes], [("Grade 1 Lily", "Math")])

    def test_subject_teacher_without_an_advisory_sees_every_section_they_teach_in(self):
        sci = self.post("subjects/", {"name": "Science"}).json()["id"]
        t = base.make_user("sub@a.example", self.school_a, "Teacher")
        for sec in (self.rose, self.lily, self.tulip):
            self.post("section-subjects/", {"section": sec, "subject": sci, "teacher": t.pk})
        c = APIClient(); base.sign_in_as(c, t)
        rows = c.get("/api/v1/portal/teacher/students/").json()
        self.assertEqual(sorted(r["name"] for r in rows), ["Kid 1", "Kid 2", "Kid 3"])
        self.assertTrue(all(not r["adviser"] and r["subjects"] == ["Science"] for r in rows))
        self.assertEqual(len(c.get("/api/v1/portal/teacher/classes/").json()), 3)

    def test_my_classes_lists_only_what_the_admin_assigned_to_this_teacher(self):
        self.post("slots/", {"section_subject": self.link, "day": 0, "start_time": "08:00", "end_time": "09:00", "room": "R1"})
        body = self.t.get("/api/v1/portal/teacher/my-classes/").json()
        self.assertEqual([(a["section_name"], a["students"]) for a in body["advisory"]], [("Grade 1 Rose", 1)])
        c = body["classes"]
        self.assertEqual([(x["section_name"], x["subject_name"], x["students"], len(x["periods"])) for x in c], [("Grade 1 Lily", "Math", 1, 1)])
        other = APIClient(); base.sign_in_as(other, base.make_user("t9@a.example", self.school_a, "Teacher"))
        self.assertEqual(other.get("/api/v1/portal/teacher/my-classes/").json(), {"advisory": [], "classes": []})

    def test_section_must_match_the_students_grade_level(self):
        from cashier.models import Student

        sid = Student.objects.create(school=self.school_a, student_no="8", name="Mix").pk
        save = lambda body: self.client.patch(f"/api/v1/school/students/{sid}/", body, format="json")
        self.assertEqual(save({"grade": "Grade 1", "section": self.tulip}).status_code, 400)  # Tulip is Grade 2
        self.assertIn("section", save({"grade": "Grade 1", "section": self.tulip}).json())
        self.assertEqual(save({"section": self.rose}).status_code, 400)  # no grade chosen
        self.assertEqual(save({"grade": "Grade 1", "section": self.rose}).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/school/students/{sid}/", {"section": self.tulip}, format="json").status_code, 400)  # grade stays Grade 1
        self.assertEqual(self.client.patch(f"/api/v1/school/students/{sid}/", {"grade": "Grade 2", "section": self.tulip}, format="json").status_code, 200)

    def test_recorded_grades_block_deleting_their_section_subject_or_assignment(self):
        self.t.put("/api/v1/portal/teacher/grades/", {"section_subject": self.link, "student": self.k_lily.pk, "quarter": 1, "score": "90"}, format="json")
        from .models import Grade, Subject
        for url in (f"section-subjects/{self.link}/", f"sections/{self.lily}/", f"subjects/{Subject.objects.get(name='Math').pk}/"):
            r = self.client.delete(f"/api/v1/school/academics/{url}")
            self.assertEqual(r.status_code, 400, url)
            self.assertIn("recorded grades", r.json()["detail"])
        self.assertEqual(Grade.objects.count(), 1)
        self.assertEqual(self.client.delete(f"/api/v1/school/academics/sections/{self.tulip}/").status_code, 204)  # no grades there

    def test_section_grade_level_must_be_a_real_grade_level(self):
        y = self.year("2033-2034")
        self.assertEqual(self.client.post("/api/v1/school/academics/sections/", {"school_year": y, "grade_level": "Grade 77", "name": "Q"}, format="json").status_code, 400)


class GradeReportTests(AcademicsTestCase):
    def setUp(self):
        super().setUp()
        self.year = SchoolYear.objects.create(school=self.school_a, name="2030-2031")
        section = Section.objects.create(school=self.school_a, school_year=self.year, grade_level="Grade 7", name="Ruby")
        links = [SectionSubject.objects.create(school=self.school_a, section=section, subject=Subject.objects.create(school=self.school_a, name=n))
                 for n in ("Math", "Science")]
        def student(no, math, science):
            s = Student.objects.create(school=self.school_a, student_no=no, name=no, grade="Grade 7", section=section)
            for link, marks in zip(links, (math, science)):
                for quarter, score in enumerate(marks, 1):
                    Grade.objects.create(school=self.school_a, student=s, section_subject=link, quarter=quarter, score=score)
        student("pass", [74, 75, 75, 74], [90, 90, 90, 90])  # 74.5 rounds up to 75
        student("fail", [74, 74, 74, 75], [90, 90, 90, 90])
        student("late", [60, 60, 60, 60], [90, 90, 90])
        Student.objects.create(school=self.school_a, student_no="none", name="none", grade="Grade 7")
        self.url = f"/api/v1/school/reports/grades/?year={self.year.pk}"

    def test_counts_and_failed_subjects(self):
        r = self.client.get(self.url).json()
        self.assertEqual(r["totals"], {"passed": 1, "failed": 1, "incomplete": 1})
        self.assertEqual([(f["name"], f["subjects"]) for f in r["failed"]], [("fail", [{"name": "Math", "grade": 74}])])
        self.assertEqual(r["sections"][0]["section"], "Ruby")

    def test_only_the_admin_of_that_school(self):
        self.assertEqual(self.client_b.get(self.url).status_code, 404)
        base.sign_in_as(self.client, self.teacher_a)
        self.assertEqual(self.client.get(self.url).status_code, 403)


class CopyYearTests(AcademicsTestCase):
    def setUp(self):
        super().setUp()
        self.old, self.new = self.year("2025-2026"), self.year("2026-2027")
        self.math = self.post("subjects/", {"name": "Math"}).json()["id"]
        self.rose = self.post("sections/", {"school_year": self.old, "grade_level": "Grade 2", "name": "Rose", "adviser": self.teacher_a.pk}).json()["id"]
        self.post("section-subjects/", {"section": self.rose, "subject": self.math, "teacher": self.teacher_a.pk})

    def copy(self, year, client=None):
        return self.post(f"years/{year}/copy/", {}, client)

    def test_sections_subjects_and_teachers_are_copied_once(self):
        r = self.copy(self.new)
        self.assertEqual((r.status_code, r.json()), (201, {"from": "2025-2026", "sections": 1, "subjects": 1}))
        s = Section.objects.get(school_year=self.new)
        link = s.subjects.get()
        self.assertEqual((s.grade_level, s.name, s.adviser, link.subject_id, link.teacher), ("Grade 2", "Rose", self.teacher_a, self.math, self.teacher_a))
        self.assertEqual(self.copy(self.new).status_code, 400)
        self.assertEqual(Section.objects.count(), 2)

    def test_a_suspended_teacher_is_left_out(self):
        self.teacher_a.status = "Suspended"
        self.teacher_a.save()
        self.copy(self.new)
        s = Section.objects.get(school_year=self.new)
        self.assertEqual((s.adviser, s.subjects.get().teacher), (None, None))

    def test_nothing_earlier_to_copy_and_other_schools(self):
        self.assertEqual(self.copy(self.old).status_code, 400)
        self.assertEqual(self.copy(self.new, self.client_b).status_code, 404)
        theirs = self.year("2027-2028", self.client_b)
        self.assertEqual(self.copy(theirs, self.client_b).status_code, 400)
        self.assertEqual(Section.objects.count(), 1)


class SectionStudentTests(AcademicsTestCase):
    def test_add_several_students_of_the_grade_only(self):
        y = self.year()
        sid = self.post("sections/", {"school_year": y, "grade_level": "Grade 7", "name": "Rose"}).json()["id"]
        make = lambda school, no, grade: Student.objects.create(school=school, student_no=no, name=f"Kid {no}", grade=grade)
        one, two = make(self.school_a, "1", "Grade 7"), make(self.school_a, "2", "Grade 7")
        older, other = make(self.school_a, "3", "Grade 8"), make(self.school_b, "4", "Grade 7")
        url = f"sections/{sid}/students/"
        for bad in ([one.pk, older.pk], [other.pk], []):
            self.assertEqual(self.post(url, {"students": bad}).status_code, 400, bad)
        self.assertFalse(Student.objects.filter(section_id=sid).exists())
        self.assertEqual(self.post(url, {"students": [one.pk]}, self.client_b).status_code, 404)
        r = self.post(url, {"students": [one.pk, two.pk]})
        self.assertEqual((r.status_code, r.json()["added"]), (200, 2))
        self.assertEqual(set(Student.objects.filter(section_id=sid).values_list("pk", flat=True)), {one.pk, two.pk})


class HonorStudentTests(AcademicsTestCase):
    URL = "/api/v1/portal/teacher/honors/"

    def setUp(self):
        super().setUp()
        self.section = Section.objects.create(school=self.school_a, school_year_id=self.year(), grade_level="Grade 7", name="Rose", adviser=self.teacher_a)
        self.links = [SectionSubject.objects.create(school=self.school_a, section=self.section, subject=Subject.objects.create(school=self.school_a, name=n))
                      for n in ("Math", "Science")]
        self.adviser = APIClient()
        base.sign_in_as(self.adviser, self.teacher_a)

    def student(self, name, *scores, quarters=(1,), **kw):
        """One score per subject, the same in each of the quarters. None leaves that subject ungraded."""
        s = Student.objects.create(**{"school": self.school_a, "student_no": name, "name": name, "grade": "Grade 7", "section": self.section, **kw})
        Grade.objects.bulk_create(Grade(school=self.school_a, student=s, section_subject=link, quarter=q, score=score)
                                  for link, score in zip(self.links, scores) for q in quarters if score is not None)
        return s

    def advisory(self, client=None):
        r = (client or self.adviser).get(self.URL)
        self.assertEqual(r.status_code, 200)
        return r.json()["advisory"]

    def ranks(self, period="1"):
        return [(r["rank"], r["name"], r["average"]) for r in self.advisory()["periods"][period]["ranked"]]

    def test_average_of_all_subjects_with_ties_sharing_a_rank(self):
        self.student("Cruz", 90, 95)
        self.student("Abad", 95, 90)
        self.student("Diaz", 99, 98)
        self.student("Bautista", 80, "80.01")
        self.assertEqual(self.ranks(), [(1, "Diaz", "98.50"), (2, "Abad", "92.50"), (2, "Cruz", "92.50"), (4, "Bautista", "80.01")])
        self.assertEqual(set(self.advisory()["periods"]["1"]["ranked"][0]), {"rank", "name", "average"})  # no subject grades

    def test_only_the_first_ten_places_but_every_tie_at_the_last(self):
        for i in range(9):
            self.student(f"S{i}", 99 - i, 99 - i)
        for name in ("X", "Y"):
            self.student(name, 85, 85)
        self.student("Z", 84, 84)
        self.assertEqual([r[:2] for r in self.ranks()][-2:], [(10, "X"), (10, "Y")])
        self.assertEqual(len(self.ranks()), 11)

    def test_missing_failing_and_inactive_students_are_not_ranked(self):
        self.student("Passed", 75, 75)
        self.student("Failed", 100, "74.99")
        self.student("Waiting", 100, None)
        self.student("Left", 100, 100, status="Inactive")
        quarter = self.advisory()["periods"]["1"]
        self.assertEqual([r["name"] for r in quarter["ranked"]], ["Passed"])
        self.assertEqual(quarter["waiting"], 1)

    def test_whole_year_needs_all_four_quarters_and_uses_final_grades(self):
        every = (1, 2, 3, 4)
        self.student("Full", 90, 91, quarters=every)
        self.student("Three", 99, 99, quarters=(1, 2, 3))
        self.student("Low", "74.49", 100, quarters=every)
        recovered = self.student("Recovered", 80, 80, quarters=every)
        Grade.objects.filter(student=recovered, section_subject=self.links[0], quarter=4).update(score=70)  # final grade 78
        self.assertEqual(self.ranks("year"), [(1, "Full", "90.50"), (2, "Recovered", "78.75")])
        self.assertNotIn("Recovered", [r[1] for r in self.ranks("4")])
        a = self.advisory()
        self.assertEqual((a["periods"]["year"]["waiting"], a["latest_quarter"]), (1, 4))

    def test_only_the_adviser_of_the_current_section_sees_it(self):
        self.student("Ana", 90, 90)
        subject_teacher, other_school = base.make_user("t2@a.example", self.school_a, "Teacher"), self.teacher_b
        self.links[0].teacher = subject_teacher
        self.links[0].save()
        for user in (subject_teacher, other_school):
            client = APIClient()
            base.sign_in_as(client, user)
            self.assertIsNone(self.advisory(client), user.email)
        self.assertEqual(self.client.get(self.URL).status_code, 403)  # the school admin
        self.section.school_year.is_current = False
        self.section.school_year.save()
        self.assertIsNone(self.advisory())

    def test_a_section_with_no_subjects_or_students(self):
        self.assertEqual(self.advisory()["periods"]["1"], {"ranked": [], "waiting": 0})
        SectionSubject.objects.all().delete()
        self.student("Ana")
        a = self.advisory()
        self.assertEqual((a["subjects"], a["periods"]["1"]), (0, {"ranked": [], "waiting": 1}))
