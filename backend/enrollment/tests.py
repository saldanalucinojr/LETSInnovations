from datetime import timedelta
from itertools import count
from unittest import mock

from django.utils import timezone
from rest_framework.test import APIClient

from academics.models import SchoolYear, Section
from accounts.models import AuditEvent
from accounts.tests import make_user
from cashier.models import Student
from cashier.tests import CashierTestCase, base
from schools.models import School

from . import services
from .models import NEW_STUDENT_GRADES, Application, StudentDetails

APPS = "/api/v1/applications/"
PASSWORD = "chosen-by-lia-1"
sent = count(1)  # a username can wait only once


def form(**kw):
    return {"kind": "New student" if kw.get("grade") in NEW_STUDENT_GRADES else "Transferee", "previous_school": "Hill School", "last_name": "Reyes", "first_name": "Lia", "middle_name": "Cruz", "birth_date": "2018-03-04", "sex": "Female",
            "birth_place": "Cebu City", "mother_tongue": "Cebuano", "lrn": "123456789012", "grade": "Grade 3", "address": "1 Mango St, Cebu City", "barangay": "Lahug", "city": "Cebu City", "province": "Cebu",
            "contact_number": "0912 345 6789", "guardian_name": "Rosa Reyes", "guardian_relationship": "Mother", "guardian_phone": "0912 345 6780",
            "consent": True, "consent_name": "Rosa Reyes", "username": f"lia.reyes{next(sent)}", "password": PASSWORD, **kw}


class EnrollmentTestCase(CashierTestCase):
    def setUp(self):
        super().setUp()
        for school in (self.school_a, self.school_b):
            school.registration_open = True
            school.save()
        self.reg_a = self.admin_client(base.make_user("reg@a.example", self.school_a, "Registrar"))
        self.reg_b = self.admin_client(base.make_user("reg@b.example", self.school_b, "Registrar"))
        self.adm_a = self.admin_client(self.admin_a)
        self.adm_b = self.admin_client(base.make_user("admin@b.example", self.school_b, "School admin"))

    def send(self, school=None, **kw):
        return APIClient().post(f"/api/v1/enroll/{(school or self.school_a).slug}/", form(**kw), format="json")

    def apply(self, school=None, **kw):
        r = self.send(school, **kw)
        self.assertEqual(r.status_code, 201, r.content)
        return Application.objects.latest("id")


class PublicFormTests(EnrollmentTestCase):
    def test_link_decides_the_school_and_staff_fields_are_ignored(self):
        a = self.apply(school=self.school_a, school_id=self.school_b.pk, status="Rejected", documents=["ID photo"], consent_role="Student")
        self.assertEqual((a.school_id, a.status, a.documents, a.name), (self.school_a.pk, "Pending", [], "Reyes, Lia Cruz"))
        self.assertEqual((a.consent_role, a.consent_name), ("Parent or guardian", "Rosa Reyes"))
        self.assertIsNotNone(a.consent_at)

    def test_get_shows_only_the_name_and_whether_it_is_open(self):
        url = f"/api/v1/enroll/{self.school_a.slug}/"
        self.assertEqual(APIClient().get(url).json(), {"school": "School A", "open": True})
        self.assertEqual(APIClient().get("/api/v1/enroll/no-such-school/").status_code, 404)

    def test_closed_or_suspended_schools_take_nothing(self):
        self.school_a.registration_open = False
        self.school_a.save()
        self.school_b.status = "Suspended"
        self.school_b.save()
        for school in (self.school_a, self.school_b):
            self.assertFalse(APIClient().get(f"/api/v1/enroll/{school.slug}/").json()["open"])
            self.assertEqual(self.send(school).status_code, 403)
        self.assertEqual(Application.objects.count(), 0)

    def test_the_guardian_phone_is_optional(self):
        self.assertEqual(self.send(guardian_phone="").status_code, 201)
        self.assertEqual(Application.objects.get().guardian_phone, "")

    def test_bad_input_is_refused(self):
        for bad in ({"consent": False}, {"consent_name": ""}, {"lrn": "123"}, {"lrn": ""}, {"birth_date": "2999-01-01"}, {"birth_date": "1800-01-01"}, {"grade": "Grade 99"},
                    {"last_name": ""}, {"guardian_phone": "call me"}, {"contact_number": "abc"}, {"previous_school": ""}, {"kind": "New student"}, {"username": ""}, {"username": "a b"}, {"password": ""}, {"password": "1234567"}):
            r = self.send(**bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn(next(iter(bad)), r.json())

    def test_the_grade_level_decides_new_or_transferee(self):
        for grade, right, wrong in (("K-1", "New student", "Transferee"), ("K-2", "New student", "Transferee"), ("Grade 1", "New student", "Transferee"),
                                    ("Grade 7", "New student", "Transferee"), ("Grade 11", "New student", "Transferee"), ("Grade 3", "Transferee", "New student"), ("Grade 12", "Transferee", "New student")):
            self.assertEqual(self.send(grade=grade, kind=wrong).json(), {"kind": [f"A student in {grade} is registered as {right}."]})
            self.assertEqual(self.send(grade=grade, kind=right).status_code, 201, grade)

    def test_an_adult_student_consents_for_themselves(self):
        self.assertEqual(self.apply(birth_date="1990-01-01", consent_name="Lia Reyes").consent_role, "Student")

    def test_strand_is_kept_for_senior_high_only(self):
        self.assertEqual(self.apply(grade="Grade 11", strand="STEM").strand, "STEM")
        self.assertEqual(self.apply(grade="Grade 3", strand="STEM").strand, "")

    def test_the_trap_box_saves_nothing(self):
        self.assertEqual(self.send(website="http://spam.example").status_code, 201)
        self.assertEqual(Application.objects.count(), 0)

    def test_limits(self):
        with mock.patch.object(services, "MAX_PENDING", 1):
            self.apply()
            self.assertEqual(self.send().status_code, 400)
            self.assertEqual(self.send(self.school_b).status_code, 201)  # one full school does not block another
        self.assertEqual({self.send(consent=False).status_code for _ in range(130)}, {400})  # one school's Wi-Fi is never cut off


class TenantIsolationTests(EnrollmentTestCase):
    def test_no_school_can_reach_another_schools_applications(self):
        a, b = self.apply(self.school_a), self.apply(self.school_b)
        for own, other, clients in ((a, b, (self.adm_a, self.reg_a)), (b, a, (self.adm_b, self.reg_b))):
            for c in clients:
                self.assertEqual([x["id"] for x in c.get(APPS).json()], [own.pk])
                url = f"{APPS}{other.pk}/"
                self.assertEqual(c.get(url).status_code, 404)
                self.assertEqual(c.patch(url, {"first_name": "Hacked"}, format="json").status_code, 404)
                self.assertEqual(c.post(url + "approve/", {}, format="json").status_code, 404)
                self.assertEqual(c.post(url + "reject/", {"reason": "x"}, format="json").status_code, 404)
        for x in (a, b):
            x.refresh_from_db()
            self.assertEqual((x.status, x.first_name), ("Pending", "Lia"))
        self.assertEqual(Student.objects.count(), 2)

    def test_the_service_itself_refuses_another_school(self):
        from django.http import Http404

        b = self.apply(self.school_b)
        for call in (lambda: services.approve_application(actor=self.admin_a, pk=b.pk), lambda: services.reject_application(actor=self.admin_a, pk=b.pk, reason="x"),
                     lambda: services.update_application(actor=self.admin_a, pk=b.pk, data={"first_name": "x"})):
            self.assertRaises(Http404, call)

    def test_only_the_admin_and_registrar_may_open_applications(self):
        a = self.apply()
        clients = [APIClient(), self.client, self.admin_client(self.super_admin)] + [
            self.admin_client(base.make_user(f"{r.lower()}@a.example", self.school_a, r)) for r in ("Teacher", "Student", "Parent")]
        for c in clients:
            for call in (c.get(APPS), c.get(f"{APPS}{a.pk}/"), c.patch(f"{APPS}{a.pk}/", {}, format="json"),
                         c.post(f"{APPS}{a.pk}/approve/", {}, format="json"), c.post(f"{APPS}{a.pk}/reject/", {"reason": "x"}, format="json")):
                self.assertIn(call.status_code, (401, 403))
        self.assertTrue(Application.objects.filter(pk=a.pk, status="Pending").exists())

    def test_another_schools_section_is_refused_on_approval(self):
        a = self.apply()
        year = SchoolYear.objects.create(school=self.school_b, name="2026-2027")
        section = Section.objects.create(school=self.school_b, school_year=year, name="Ruby", grade_level="Grade 3")
        r = self.adm_a.post(f"{APPS}{a.pk}/approve/", {"section": section.pk}, format="json")
        self.assertEqual((r.status_code, list(r.json())), (400, ["section"]))

    def test_duplicate_warnings_never_mention_another_school(self):
        self.apply(self.school_b)
        a = self.apply(self.school_a)
        self.assertEqual(self.reg_a.get(f"{APPS}{a.pk}/").json()["duplicates"], [])


    def test_staff_get_the_link_of_their_own_school_only(self):
        url = f"{APPS}link/"
        self.assertEqual(self.reg_a.get(url).json(), {"school": "School A", "slug": self.school_a.slug, "open": True})
        self.assertEqual(self.reg_b.get(url).json()["slug"], self.school_b.slug)
        self.assertEqual(self.admin_client(base.make_user("teach@a.example", self.school_a, "Teacher")).get(url).status_code, 403)
        self.assertEqual(APIClient().get(url).status_code, 401)


class DecisionTests(EnrollmentTestCase):
    def test_approval_makes_a_student_with_details_and_removes_the_application(self):
        a = self.apply()
        self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"first_name": "Leah", "documents": ["ID photo"]}, format="json").status_code, 200)
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        s = Student.objects.get(pk=r.json()["id"])
        self.assertEqual((s.student_no, s.school_id, s.name, s.grade, s.guardian_name), ("123456789012", self.school_a.pk, "Reyes, Leah Cruz", "Grade 3", "Rosa Reyes"))
        self.assertEqual((s.details.lrn, s.details.documents, s.details.consent_name), ("123456789012", ["ID photo"], "Rosa Reyes"))
        self.assertFalse(Application.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(school=self.school_a, text__contains="approved").exists())
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").status_code, 404)

    def test_only_the_admin_sets_a_section_and_it_must_fit_the_grade(self):
        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027")
        ruby = Section.objects.create(school=self.school_a, school_year=year, name="Ruby", grade_level="Grade 3")
        jade = Section.objects.create(school=self.school_a, school_year=year, name="Jade", grade_level="Grade 4")
        a, b = self.apply(), self.apply(lrn="2" * 12)
        self.reg_a.post(f"{APPS}{a.pk}/approve/", {"section": ruby.pk}, format="json")
        self.assertIsNone(Student.objects.get(student_no="123456789012").section_id)
        self.assertEqual(self.adm_a.post(f"{APPS}{b.pk}/approve/", {"section": jade.pk}, format="json").status_code, 400)
        self.assertEqual(self.adm_a.post(f"{APPS}{b.pk}/approve/", {"section": ruby.pk}, format="json").status_code, 201)
        self.assertEqual(Student.objects.get(student_no="2" * 12).section_id, ruby.pk)

    def test_an_lrn_in_use_or_missing_is_refused_and_the_application_stays(self):
        a = self.apply()
        Student.objects.create(school=self.school_b, student_no=a.lrn, name="B")  # another school's number does not matter
        taken = Student.objects.create(school=self.school_a, student_no=a.lrn, name="A")
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual((r.status_code, list(r.json())), (400, ["lrn"]))
        taken.delete()
        Application.objects.update(lrn="")  # sent before the LRN was required
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual((r.status_code, list(r.json())), (400, ["lrn"]))
        self.assertTrue(Application.objects.filter(pk=a.pk).exists())
        self.assertFalse(StudentDetails.objects.exists())

    def log_in(self, username, password=PASSWORD):
        client = APIClient()
        return client, client.post("/api/v1/auth/login/", {"email": username, "password": password}, format="json")

    def test_the_student_logs_in_with_what_they_chose_once_approved(self):
        a = self.apply(username="Lia.Reyes", last_name="Dela Peña")
        self.assertNotIn(PASSWORD, a.password)
        for shown in (self.reg_a.get(f"{APPS}{a.pk}/").json(), self.reg_a.get(APPS).json()[0]):
            self.assertNotIn("password", shown)
        self.assertEqual((self.reg_a.get(f"{APPS}{a.pk}/").json()["has_password"], self.log_in("lia.reyes")[1].status_code), (True, 401))
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["login"]), (201, "lia.reyes"))
        self.assertNotIn("password", r.content.decode())
        me, body = self.log_in("lia.reyes")
        self.assertEqual((body.json()["role"], body.json()["school"]), ("Student", self.school_a.pk))
        self.assertEqual(me.get("/api/v1/portal/student/").status_code, 200)
        user = Student.objects.get(pk=r.json()["id"]).user
        self.assertEqual((user.first_name, user.last_name), ("Lia", "Dela Peña"))

    def test_a_username_waits_once_at_every_school(self):
        self.apply(self.school_b, username="lia")
        for taken in ("lia", "LIA", self.admin_a.email):
            self.assertEqual(list(self.send(username=taken).json()), ["username"], taken)
        mine = self.apply(username="lia2")
        self.assertEqual(self.reg_a.patch(f"{APPS}{mine.pk}/", {"username": "lia"}, format="json").status_code, 400)
        self.assertEqual(self.reg_a.patch(f"{APPS}{mine.pk}/", {"username": "lia2"}, format="json").status_code, 200)  # its own

    def test_staff_may_correct_the_username_and_type_another_password(self):
        a = self.apply()
        self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"username": "lia.r"}, format="json").json()["username"], "lia.r")
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {"password": "short"}, format="json").status_code, 400)
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {"password": "typed-by-staff-1"}, format="json").status_code, 201)
        self.assertEqual([self.log_in("lia.r", p)[1].status_code for p in (PASSWORD, "typed-by-staff-1")], [401, 200])

    def test_one_sent_before_log_ins_were_asked_needs_them_from_staff(self):
        a = self.apply()
        Application.objects.update(username="", password="")
        approve = lambda **data: self.adm_a.post(f"{APPS}{a.pk}/approve/", data, format="json")
        for missing in ({}, {"username": "lia.r"}, {"password": "typed-by-staff-1"}):
            self.assertEqual(approve(**missing).status_code, 400, missing)
        self.assertEqual(approve(username="lia.r", password="typed-by-staff-1").status_code, 201)
        self.assertEqual(self.log_in("lia.r", "typed-by-staff-1")[1].status_code, 200)

    def test_a_kindergarten_pupil_may_have_no_lrn_until_staff_enter_it(self):
        self.assertEqual(self.send(lrn="", grade="Grade 1").status_code, 400)
        a = self.apply(lrn="", grade="K-1")
        self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"grade": "Grade 1"}, format="json").status_code, 400)
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").json()
        self.assertEqual((r["student_no"], r["login"]), (a.transaction_no, a.username))
        with mock.patch.object(services, "new_transaction_no", side_effect=[a.transaction_no, "333333"]):
            self.assertEqual(self.apply().transaction_no, "333333")  # never a number a pupil already uses
        url = f"/api/v1/students/{r['id']}/details/"
        Student.objects.create(school=self.school_a, student_no="4" * 12, name="Has it")
        bad = self.reg_a.patch(url, {"lrn": "4" * 12}, format="json")
        self.assertEqual((bad.status_code, list(bad.json())), (400, ["lrn"]))
        self.assertEqual(self.reg_a.patch(url, {"lrn": "5" * 12}, format="json").json()["student_no"], "5" * 12)
        s = Student.objects.get(pk=r["id"])
        self.assertEqual((s.student_no, s.user.email), ("5" * 12, a.username))
        self.reg_a.patch(f"/api/v1/students/{self.stu_a.pk}/details/", {"lrn": "6" * 12}, format="json")
        self.stu_a.refresh_from_db()
        self.assertEqual(self.stu_a.student_no, "A-001")  # added by hand: keeps the school's number

    def test_editing_the_number_keeps_the_lrn_in_details_the_same(self):
        a = self.apply()
        sid = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").json()["id"]
        self.assertEqual(self.adm_a.patch(f"/api/v1/school/students/{sid}/", {"student_no": "9" * 12}, format="json").status_code, 200)
        self.assertEqual(StudentDetails.objects.get(student_id=sid).lrn, "9" * 12)

    def test_staff_register_a_walk_in_for_their_own_school_even_when_closed(self):
        self.school_a.registration_open = False
        self.school_a.save()
        for c in (self.adm_a, self.reg_a):
            r = c.post(APPS, form(school=self.school_b.pk), format="json")
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(Application.objects.get(transaction_no=r.json()["transaction_no"]).school_id, self.school_a.pk)
        self.assertEqual(self.reg_a.post(APPS, form(consent=False), format="json").status_code, 400)
        for c in (APIClient(), self.client, self.admin_client(self.super_admin), self.admin_client(base.make_user("t@a.example", self.school_a, "Teacher"))):
            self.assertIn(c.post(APPS, form(), format="json").status_code, (401, 403))
        self.assertEqual(Application.objects.count(), 2)

    def test_the_family_gets_a_transaction_number_staff_can_find(self):
        numbers = iter(["111111", "111111", "222222", "111111"])
        with mock.patch.object(services, "new_transaction_no", lambda: next(numbers)):
            numbers_given = [self.send(school).json()["transaction_no"] for school in (self.school_a, self.school_a, self.school_b)]
        self.assertEqual(numbers_given, ["111111", "222222", "111111"])  # unique in a school, checked before saving
        self.assertEqual([a["transaction_no"] for a in self.reg_a.get(APPS).json()], ["111111", "222222"])
        self.assertRegex(self.send().json()["transaction_no"], r"^[1-9][0-9]{5}$")
        a = Application.objects.filter(school=self.school_a).first()
        self.reg_a.patch(f"{APPS}{a.pk}/", {"transaction_no": "999999"}, format="json")
        a.refresh_from_db()
        self.assertEqual(a.transaction_no, "111111")

    def test_duplicates_are_shown_to_staff(self):
        a = self.apply()
        self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        b, c = self.apply(lrn="2" * 12), self.apply(first_name="Other")
        self.assertEqual(self.reg_a.get(f"{APPS}{b.pk}/").json()["duplicates"], ["Reyes, Lia Cruz is already a student, no. 123456789012."])
        self.assertEqual(len(self.reg_a.get(f"{APPS}{c.pk}/").json()["duplicates"]), 1)  # the same LRN

    def test_students_added_by_hand_are_found_by_name_unless_the_birth_date_differs(self):
        a = self.apply()
        found = lambda: self.reg_a.get(f"{APPS}{a.pk}/").json()["duplicates"]
        Student.objects.create(school=self.school_b, student_no="B-1", name="Reyes, Lia")
        self.assertEqual(found(), [])
        Student.objects.create(school=self.school_a, student_no="H-1", name="Reyes, Lia M")  # only a full name
        s = Student.objects.create(school=self.school_a, student_no="H-2", name="Reyes, Lia", first_name="Lia", last_name="Reyes")
        self.assertEqual(len(found()), 2)
        StudentDetails.objects.create(student=s, birth_date="2001-01-01")
        self.assertEqual(found(), ["Reyes, Lia M is already a student, no. H-1."])

    def test_rejection_needs_a_reason_and_is_deleted_after_seven_days(self):
        a, url = self.apply(), None
        url = f"{APPS}{a.pk}/"
        self.assertEqual(self.reg_a.post(url + "reject/", {"reason": " "}, format="json").status_code, 400)
        self.assertEqual(self.reg_a.post(url + "reject/", {"reason": "No slots"}, format="json").json()["reason"], "No slots")
        for r in (self.reg_a.post(url + "reject/", {"reason": "x"}, format="json"), self.reg_a.post(url + "approve/", {}, format="json"),
                  self.reg_a.patch(url, {"first_name": "x"}, format="json")):
            self.assertEqual(r.status_code, 400)
        self.assertFalse(AuditEvent.objects.filter(text__contains="Reyes").exists())
        Application.objects.update(decided_at=timezone.now() - timedelta(days=6, hours=23))
        self.assertEqual(len(self.reg_a.get(APPS).json()), 1)
        Application.objects.update(decided_at=timezone.now() - timedelta(days=7, hours=1))
        self.assertEqual(self.reg_a.get(APPS).json(), [])
        self.assertFalse(Application.objects.exists())

    def test_consent_cannot_be_rewritten_by_staff(self):
        a = self.apply()
        self.reg_a.patch(f"{APPS}{a.pk}/", {"consent_name": "Someone else"}, format="json")
        a.refresh_from_db()
        self.assertEqual(a.consent_name, "Rosa Reyes")


class StudentDetailsTests(EnrollmentTestCase):
    def url(self, s):
        return f"/api/v1/students/{s.pk}/details/"

    def test_each_role_sees_details_only_of_students_it_already_sees(self):
        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027")
        teacher = base.make_user("t@a.example", self.school_a, "Teacher")
        mine = Section.objects.create(school=self.school_a, school_year=year, name="Ruby", grade_level="Grade 3", adviser=teacher)
        pupil, parent = base.make_user("s@a.example", self.school_a, "Student"), base.make_user("p@a.example", self.school_a, "Parent")
        kid = Student.objects.create(school=self.school_a, student_no="K-1", name="Kid", section=mine, user=pupil, parent=parent)
        for user in (teacher, pupil, parent):
            c = self.admin_client(user)
            self.assertEqual(c.get(self.url(kid)).status_code, 200, user)
            self.assertEqual(c.get(self.url(self.stu_a)).status_code, 404, user)
            self.assertEqual(c.patch(self.url(kid), {"lrn": "1" * 12}, format="json").status_code, 403, user)
        self.assertEqual(self.client.get(self.url(kid)).status_code, 200)  # a cashier
        self.assertEqual(self.client.patch(self.url(kid), {"lrn": "1" * 12}, format="json").status_code, 403)
        self.assertEqual(APIClient().get(self.url(kid)).status_code, 401)
        self.assertEqual(self.admin_client(self.super_admin).get(self.url(kid)).status_code, 403)

    def test_admin_and_registrar_edit_their_own_schools_students_only(self):
        for c in (self.adm_a, self.reg_a):
            r = c.patch(self.url(self.stu_a), {"address": "2 Pine St", "birth_date": None}, format="json")
            self.assertEqual((r.status_code, r.json()["address"]), (200, "2 Pine St"))
            self.assertEqual(c.get(self.url(self.stu_b)).status_code, 404)
            self.assertEqual(c.patch(self.url(self.stu_b), {"address": "x"}, format="json").status_code, 404)
        self.assertEqual(StudentDetails.objects.count(), 1)


class SchoolLinkTests(EnrollmentTestCase):
    def test_admin_opens_and_closes_only_their_own_school(self):
        self.assertEqual(self.adm_a.patch("/api/v1/school/", {"registration_open": False, "name": "Hacked", "slug": "x"}, format="json").json()["registration_open"], False)
        self.school_a.refresh_from_db(), self.school_b.refresh_from_db()
        self.assertEqual((self.school_a.registration_open, self.school_a.name, self.school_a.slug, self.school_b.registration_open), (False, "School A", "school-a", True))
        self.assertEqual(self.reg_a.patch("/api/v1/school/", {"registration_open": True}, format="json").status_code, 403)

    def test_links_are_unique_and_survive_a_rename(self):
        self.assertFalse(base.make_school("Niño School").registration_open)
        self.assertEqual(base.make_school("School-A").slug, "school-a-2")
        self.assertEqual(base.make_school("学校").slug, "school")
        self.school_a.name = "New Name"
        self.school_a.save()
        self.assertEqual(self.school_a.slug, "school-a")


class BellTests(EnrollmentTestCase):
    url = APPS + "pending/"

    def test_counts_only_this_schools_pending_applications(self):
        first = self.apply(lrn="111111111111")
        self.apply(lrn="222222222222", first_name="Mia")
        self.apply(school=self.school_b, lrn="333333333333")
        first.status = "Rejected"
        first.save()
        for client in (self.adm_a, self.reg_a):
            r = client.get(self.url).json()
            self.assertEqual((r["count"], len(r["latest"])), (1, 1))
        self.assertEqual(set(r["latest"][0]), {"id", "name", "grade", "transaction_no", "created_at"})

    def test_cashier_and_anonymous_are_refused(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(APIClient().get(self.url).status_code, 401)


class OldStudentTests(EnrollmentTestCase):
    url = "/api/v1/portal/student/enrollment/"

    def setUp(self):
        super().setUp()
        self.old = self.enrolled(self.reg_a, self.apply())
        StudentDetails.objects.filter(student=self.old).update(enrolled_at=None)  # on record from before, not approved for this year
        self.me = self.admin_client(self.old.user)

    def enrolled(self, staff, application):
        return Student.objects.get(pk=staff.post(f"{APPS}{application.pk}/approve/", {}, format="json").json()["id"])

    def register(self, client=None, **kw):
        return (client or self.me).post(self.url, {"grade": "Grade 4", "consent": True, **kw}, format="json")

    def test_they_see_their_own_details_and_the_grades_open_to_them(self):
        r = self.me.get(self.url).json()
        self.assertEqual((r["grade"], r["grades"], r["last"], r["open"]), ("Grade 3", ["Grade 4", "Grade 5"], None, True))
        self.assertNotIn("record", r)

    def test_the_grade_must_be_one_or_two_above(self):
        for grade in ("K-1", "Grade 2", "Grade 3", "Grade 6"):
            r = self.register(grade=grade)
            self.assertEqual((r.status_code, list(r.json())), (400, ["grade"]), grade)
        self.assertEqual(self.register(grade="Grade 5").status_code, 201)
        Student.objects.filter(pk=self.old.pk).update(grade="Grade 11")
        self.assertEqual(self.me.get(self.url).json()["grades"], ["Grade 12"])
        for grade in ("Grade 12", ""):
            Student.objects.filter(pk=self.old.pk).update(grade=grade)
            self.assertEqual(self.me.get(self.url).json()["grades"], [])

    def test_the_school_keeps_name_lrn_and_birth_date_whatever_is_sent(self):
        other = self.enrolled(self.reg_b, self.apply(self.school_b))
        self.assertEqual(self.register(first_name="Eve", last_name="X", lrn="9" * 12, birth_date="2001-01-01", sex="Male", student=other.pk, documents=["ID photo"]).status_code, 201)
        a = Application.objects.get()
        self.assertEqual((a.student_id, a.school_id, a.name, a.lrn, str(a.birth_date), a.sex, a.kind, a.documents),
                         (self.old.pk, self.school_a.pk, "Reyes, Lia Cruz", "123456789012", "2018-03-04", "Female", "Old student", []))
        self.assertEqual((a.consent_name, a.consent_role), ("Reyes, Lia Cruz", "Student"))

    def test_the_box_must_be_ticked_and_the_first_agreement_stays_on_file(self):
        self.assertEqual(list(self.register(consent=False).json()), ["consent"])
        self.register()
        self.reg_a.post(f"{APPS}{Application.objects.get().pk}/approve/", {}, format="json")
        details = StudentDetails.objects.get(student=self.old)
        self.assertEqual((details.consent_name, details.consent_role), ("Rosa Reyes", "Parent or guardian"))

    def test_approval_updates_the_same_student_and_keeps_the_login(self):
        section = Section.objects.create(school=self.school_a, school_year=SchoolYear.objects.create(
            school=self.school_a, name="2026-2027"), name="Rizal", grade_level="Grade 3")
        Student.objects.filter(pk=self.old.pk).update(section=section)
        StudentDetails.objects.update(documents=["ID photo"])
        login, before = self.old.user.email, Student.objects.count()
        self.register()
        a = Application.objects.get()
        seen = self.reg_a.get(f"{APPS}{a.pk}/").json()
        self.assertEqual((seen["current_grade"], seen["duplicates"], seen["kind"]), ("Grade 3", [], "Old student"))
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["id"], r.json()["login"]), (201, self.old.pk, login))
        self.old.refresh_from_db()
        details = StudentDetails.objects.get(student=self.old)
        self.assertEqual((self.old.grade, self.old.section, self.old.contact_number, details.address, details.documents), ("Grade 4", None, "0912 345 6789", "1 Mango St, Cebu City", ["ID photo"]))
        self.assertEqual((Student.objects.count(), Application.objects.count()), (before, 0))
        self.assertEqual(self.me.get(self.url).json()["grades"], ["Grade 5", "Grade 6"])  # still signed in

    def test_one_at_a_time_and_again_after_a_rejection(self):
        self.register()
        self.assertEqual(self.register().status_code, 400)
        a = Application.objects.get()
        self.assertEqual(self.me.get(self.url).json()["last"]["transaction_no"], a.transaction_no)
        self.reg_a.post(f"{APPS}{a.pk}/reject/", {"reason": "private note"}, format="json")
        last = self.me.get(self.url).json()["last"]
        self.assertEqual(last["status"], "Rejected")
        self.assertNotIn("private note", str(last))
        self.assertEqual(self.register().status_code, 201)

    def test_only_a_signed_in_student_can_register_as_old(self):
        self.assertEqual(self.send(kind="Old student").json().keys(), {"kind"})
        self.assertEqual(self.adm_a.post(APPS, form(kind="Old student"), format="json").status_code, 400)
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        for c in (self.adm_a, self.reg_a):
            self.assertEqual((c.get(self.url).status_code, self.register(c).status_code), (403, 403))
        new, _ = self.apply(lrn="8" * 12), self.register()
        old = Application.objects.exclude(student=None).get()
        for a, kind in ((new, "Old student"), (old, "Transferee")):
            self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"kind": kind}, format="json").status_code, 400)

    def test_closed_registration_and_other_schools(self):
        self.register()
        a = Application.objects.get()
        self.assertEqual(self.reg_b.post(f"{APPS}{a.pk}/approve/", {}, format="json").status_code, 404)
        a.delete()
        self.school_a.registration_open = False
        self.school_a.save()
        self.assertEqual(self.register().status_code, 403)

    def test_a_student_added_by_hand_needs_only_an_lrn_on_record(self):
        user = base.make_user("hand@a.example", self.school_a, "Student")
        Student.objects.filter(pk=self.stu_a.pk).update(user=user, grade="Grade 3")
        me = self.admin_client(user)
        self.assertEqual(list(self.register(me, lrn="7" * 12).json()), ["lrn"])  # typed LRNs are not taken
        StudentDetails.objects.create(student=self.stu_a, lrn="7" * 12)
        self.assertEqual(self.register(me).status_code, 201)
        a = Application.objects.get()
        self.assertEqual((a.lrn, a.birth_date, a.address), ("7" * 12, None, ""))

    def test_a_student_on_record_may_be_recorded_as_any_type(self):
        url = f"/api/v1/students/{self.old.pk}/details/"
        save = lambda kind: self.reg_a.patch(url, {"kind": kind}, format="json").status_code
        self.assertEqual([save(k) for k in ("New student", "Transferee", "Old student")], [200, 200, 200])
        self.reg_a.patch(f"/api/v1/portal/registrar/students/{self.old.pk}/grade/", {"grade": "Grade 8"}, format="json")
        self.assertEqual(self.reg_a.get(url).json()["kind"], "Old student")  # moved up from the registrar's list

    def test_an_approved_student_cannot_send_again_until_the_next_school_year(self):
        School.objects.filter(pk=self.school_a.pk).update(enrollment_year="2027-2028")
        number = self.register().json()["transaction_no"]
        self.reg_a.post(f"{APPS}{Application.objects.get().pk}/approve/", {}, format="json")
        r = self.me.get(self.url).json()
        self.assertEqual((r["enrolled"], r["last"]["status"], r["last"]["transaction_no"], r["last"]["grade"], r["last"]["school_year"]),
                         (True, "Approved", number, "Grade 4", "2027-2028"))
        again = self.register(grade="Grade 5")
        self.assertEqual((again.status_code, Application.objects.count()), (400, 0))
        School.objects.filter(pk=self.school_a.pk).update(enrollment_year="2028-2029")
        r = self.me.get(self.url).json()
        self.assertEqual((r["enrolled"], r["last"]["status"]), (False, "Approved"))
        self.assertEqual(self.register(grade="Grade 5").status_code, 201)

    def test_a_rejected_student_may_send_again(self):
        self.register()
        self.reg_a.post(f"{APPS}{Application.objects.get().pk}/reject/", {"reason": "Balance"}, format="json")
        r = self.me.get(self.url).json()
        self.assertEqual(r["last"]["status"], "Rejected")
        self.assertEqual(self.register().status_code, 201)

    def test_only_the_school_admin_sets_the_registration_year(self):
        admin = self.admin_client(make_user("boss@a.com", self.school_a, "School admin"))
        patch = lambda client, year: client.patch("/api/v1/school/", {"enrollment_year": year}, format="json").status_code
        self.assertEqual([patch(admin, y) for y in ("2027", "2027-2029", "2027-2028")], [400, 400, 200])
        self.assertEqual(patch(self.reg_a, "2028-2029"), 403)
        self.school_a.refresh_from_db()
        self.school_b.refresh_from_db()
        self.assertEqual((self.school_a.enrollment_year, self.school_b.enrollment_year), ("2027-2028", ""))

