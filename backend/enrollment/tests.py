from datetime import timedelta
from unittest import mock

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from academics.models import SchoolYear, Section
from accounts.models import AuditEvent, User
from accounts.tests import make_user
from cashier.models import Student
from cashier.tests import CashierTestCase, base
from schools.models import School

from . import services
from .models import NEW_STUDENT_GRADES, Application, StudentDetails

APPS = "/api/v1/applications/"
PASSWORD = "chosen-by-lia-1"


def form(**kw):
    return {"kind": "New student" if kw.get("grade") in NEW_STUDENT_GRADES else "Transferee", "previous_school": "Hill School", "last_name": "Reyes", "first_name": "Lia", "middle_name": "Cruz", "birth_date": "2018-03-04", "sex": "Female",
            "birth_place": "Cebu City", "mother_tongue": "Cebuano", "lrn": "123456789012", "grade": "Grade 3", "address": "1 Mango St, Cebu City", "barangay": "Lahug", "city": "Cebu City", "province": "Cebu",
            "contact_number": "0912 345 6789", "guardian_name": "Rosa Reyes", "guardian_relationship": "Mother", "guardian_phone": "0912 345 6780",
            "consent": True, "consent_name": "Rosa Reyes", "password": PASSWORD, **kw}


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
                    {"last_name": ""}, {"guardian_phone": "call me"}, {"contact_number": "abc"}, {"previous_school": ""}, {"kind": "New student"}, {"password": ""}, {"password": "1234567"}):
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

    def test_the_student_logs_in_with_the_lrn_and_the_password_they_chose_once_approved(self):
        a = self.apply(username="lia.reyes", last_name="Dela Peña")  # an old copy of the form still sends a username
        self.assertNotIn(PASSWORD, a.password)
        self.assertEqual(a.username, "")
        for shown in (self.reg_a.get(f"{APPS}{a.pk}/").json(), self.reg_a.get(APPS).json()[0]):
            self.assertNotIn("password", shown)
        self.assertEqual((self.reg_a.get(f"{APPS}{a.pk}/").json()["has_password"], self.log_in(a.lrn)[1].status_code), (True, 401))
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {"username": "typed.by.staff"}, format="json")
        self.assertEqual((r.status_code, r.json()["login"]), (201, a.lrn))
        self.assertNotIn("password", r.content.decode())
        me, body = self.log_in(a.lrn)
        self.assertEqual((body.json()["role"], body.json()["school"]), ("Student", self.school_a.pk))
        self.assertEqual(me.get("/api/v1/portal/student/").status_code, 200)
        user = Student.objects.get(pk=r.json()["id"]).user
        self.assertEqual((user.first_name, user.last_name), ("Lia", "Dela Peña"))

    def test_staff_may_type_another_password(self):
        a = self.apply()
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {"password": "short"}, format="json").status_code, 400)
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {"password": "typed-by-staff-1"}, format="json").status_code, 201)
        self.assertEqual([self.log_in(a.lrn, p)[1].status_code for p in (PASSWORD, "typed-by-staff-1")], [401, 200])

    def test_one_sent_before_the_lrn_was_the_username_keeps_what_they_chose(self):
        a = self.apply()
        Application.objects.update(username="lia")
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").json()["login"], "lia")
        b = self.apply(lrn="123456789013")
        Application.objects.update(username="", password="")  # sent before log ins were asked
        self.assertEqual(list(self.adm_a.post(f"{APPS}{b.pk}/approve/", {}, format="json").json()), ["password"])
        self.assertEqual(self.adm_a.post(f"{APPS}{b.pk}/approve/", {"password": "typed-by-staff-1"}, format="json").json()["login"], "123456789013")

    def test_a_kindergarten_pupil_may_have_no_lrn_until_staff_enter_it(self):
        self.assertEqual(self.send(lrn="", grade="Grade 1").status_code, 400)
        a = self.apply(lrn="", grade="K-1")
        self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"grade": "Grade 1"}, format="json").status_code, 400)
        r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").json()
        self.assertEqual((r["student_no"], r["login"]), (a.transaction_no, a.transaction_no))
        with mock.patch.object(services, "new_transaction_no", side_effect=[a.transaction_no, "333333"]):
            self.assertEqual(self.apply().transaction_no, "333333")  # never a number a pupil already uses
        url = f"/api/v1/students/{r['id']}/details/"
        Student.objects.create(school=self.school_a, student_no="4" * 12, name="Has it")
        bad = self.reg_a.patch(url, {"lrn": "4" * 12}, format="json")
        self.assertEqual((bad.status_code, list(bad.json())), (400, ["lrn"]))
        self.assertEqual(self.reg_a.patch(url, {"lrn": "5" * 12}, format="json").json()["student_no"], "5" * 12)
        s = Student.objects.get(pk=r["id"])
        self.assertEqual((s.student_no, s.user.email), ("5" * 12, "5" * 12))
        self.assertEqual(self.log_in("5" * 12)[1].status_code, 200)  # the password did not change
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
        numbers = iter(["111111", "111111", "222222", "111111", "333333"])
        with mock.patch.object(services, "new_transaction_no", lambda: next(numbers)):
            numbers_given = [self.send(school).json()["transaction_no"] for school in (self.school_a, self.school_a, self.school_b)]
        self.assertEqual(numbers_given, ["111111", "222222", "333333"])  # no two schools give the same one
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
        self.assertEqual(self.adm_a.patch("/api/v1/school/", {"registration_open": False, "plan": "Standard", "status": "Suspended", "slug": "x"}, format="json").json()["registration_open"], False)
        self.school_a.refresh_from_db(), self.school_b.refresh_from_db()
        self.assertEqual((self.school_a.registration_open, self.school_a.name, self.school_a.slug, self.school_b.registration_open), (False, "School A", "school-a", True))
        self.assertEqual(self.reg_a.patch("/api/v1/school/", {"registration_open": True}, format="json").status_code, 403)

    def test_admin_edits_the_profile_of_only_their_own_school(self):
        url = "/api/v1/school/"
        plan = self.school_a.plan
        r = self.adm_a.patch(url, {"name": "New Name", "tin": "123-456-789", "city": "Pasig", "id": self.school_b.pk, "plan": "Trial" if plan != "Trial" else "Standard"}, format="json")
        self.assertEqual((r.status_code, r.json()["name"], r.json()["tin"], r.json()["city"]), (200, "New Name", "123-456-789", "Pasig"))
        self.school_a.refresh_from_db(), self.school_b.refresh_from_db()
        self.assertEqual((self.school_a.name, self.school_a.slug, self.school_a.plan, self.school_a.status), ("New Name", "school-a", plan, "Active"))
        self.assertEqual((self.school_b.name, self.school_b.tin), ("School B", ""))
        for bad in ({"name": "school b"}, {"name": ""}, {"email": "x"}, {"tin": "12"}, {"phone": "abc"}, {}):
            self.assertEqual(self.adm_a.patch(url, bad, format="json").status_code, 400, bad)
        self.assertEqual(self.reg_a.patch(url, {"name": "Mine"}, format="json").status_code, 403)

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
        other = self.enrolled(self.reg_b, self.apply(self.school_b, lrn="123456789013"))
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

    def test_the_form_takes_an_old_student_of_any_grade_as_a_new_record(self):
        for lrn, grade in (("4" * 12, "Grade 7"), ("5" * 12, "Grade 9")):
            a = self.apply(kind="Old student", grade=grade, lrn=lrn, previous_school="")
            self.assertEqual((a.kind, a.student_id), ("Old student", None))
            self.assertIsNone(self.reg_a.get(f"{APPS}{a.pk}/").json()["student"])
            r = self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json")
            self.assertEqual((r.status_code, r.json()["login"]), (201, lrn), r.content)
            self.assertEqual(StudentDetails.objects.get(student_id=r.json()["id"]).kind, "Old student")
        self.assertEqual(self.adm_a.post(APPS, form(kind="Old student", lrn="6" * 12), format="json").status_code, 201)  # a walk-in

    def test_the_form_never_changes_a_student_already_on_record(self):
        password = self.old.user.password
        a = self.apply(kind="Old student", grade="Grade 4", guardian_name="Someone Else")  # the LRN of self.old
        self.assertIsNone(a.student_id)
        self.assertEqual(len(self.reg_a.get(f"{APPS}{a.pk}/").json()["duplicates"]), 1)  # staff are told
        self.assertEqual(self.reg_a.post(f"{APPS}{a.pk}/approve/", {}, format="json").status_code, 400)
        self.old.refresh_from_db()
        self.old.user.refresh_from_db()
        self.assertEqual((self.old.grade, self.old.guardian_name, self.old.user.password), ("Grade 3", "Rosa Reyes", password))

    def test_only_a_signed_in_student_is_matched_to_their_record(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        for c in (self.adm_a, self.reg_a):
            self.assertEqual((c.get(self.url).status_code, self.register(c).status_code), (403, 403))
        new, _ = self.apply(lrn="8" * 12), self.register()
        old = Application.objects.exclude(student=None).get()
        for a, kind, answer in ((new, "Old student", 200), (new, "Transferee", 200), (old, "Transferee", 400)):
            self.assertEqual(self.reg_a.patch(f"{APPS}{a.pk}/", {"kind": kind}, format="json").status_code, answer)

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


class StudentUploadTests(EnrollmentTestCase):
    """The school admin uploads the students the school already has. Passwords are given later, when a student asks."""

    URL = "/api/v1/school/students/import/"

    def setUp(self):
        super().setUp()
        self.year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        SchoolYear.objects.create(school=self.school_b, name="2026-2027", is_current=True)

    def row(self, **kw):
        return {"lrn": "111111111111", "last_name": "Dela Cruz", "first_name": "Maria Niña", "grade": "Grade 7", **kw}

    def send(self, *rows, client=None, **kw):
        return (client or self.adm_a).post(self.URL, {"students": list(rows), "save": True, "consent": True, **kw}, format="json")

    def added(self):
        return Student.objects.filter(school=self.school_a).exclude(pk=self.stu_a.pk).select_related("user", "details", "section")

    def test_a_student_is_added_with_a_username_and_no_password(self):
        r = self.send(self.row(section="Rizal", middle_name="Lim", name_extension="Jr.", birth_date="2014-03-05", sex="Female", guardian_name="Rosa", guardian_phone="0912 345 6789", address="1 Mango St"))
        self.assertEqual((r.status_code, r.json()), (200, {"added": 1, "on_file": [], "elsewhere": [], "new_sections": ["Grade 7 Rizal"]}))
        s = self.added().get()
        self.assertEqual((s.name, s.student_no, s.grade, s.section.name, s.section.school_year, s.guardian_name), ("Dela Cruz, Maria Niña Lim", "111111111111", "Grade 7", "Rizal", self.year, "Rosa"))
        self.assertEqual((s.details.kind, s.details.lrn, str(s.details.birth_date), s.details.sex, s.details.address, s.details.name_extension, s.details.enrolled_year), ("Old student", "111111111111", "2014-03-05", "Female", "1 Mango St", "Jr.", "2026-2027"))
        self.assertEqual((s.user.email, s.user.role, s.user.school, s.user.has_usable_password()), ("111111111111", "Student", self.school_a, False))
        row = next(x for x in self.adm_a.get("/api/v1/school/students/").json() if x["id"] == s.pk)
        self.assertEqual((row["login"], row["has_password"], row["student_type"]), ("111111111111", False, "Old student"))
        self.assertIn("1 added", AuditEvent.objects.filter(school=self.school_a, text__contains="uploaded a student list").get().text)

    def test_checking_saves_nothing_and_saving_needs_the_consent(self):
        r = self.send(self.row(section="Rizal"), save=False, consent=False)
        self.assertEqual(r.json(), {"added": 1, "on_file": [], "elsewhere": [], "new_sections": ["Grade 7 Rizal"]})
        self.assertEqual(self.send(self.row(), consent=False).status_code, 400)
        self.assertFalse(self.added().exists() or Section.objects.exists())

    def test_someone_who_already_has_the_lrn_as_a_username_keeps_it(self):
        make_user("111111111111", self.school_b, "Teacher")
        self.send(self.row())
        self.assertEqual(self.added().get().user.email, "111111111111-2")

    def test_students_on_file_are_skipped_and_not_changed(self):
        Student.objects.filter(pk=self.stu_a.pk).update(student_no="999999999999")
        kinder = Student.objects.create(school=self.school_a, student_no="654321", name="Uy, Lea", grade="K-1")
        r = self.send(self.row(lrn="999999999999", grade="Grade 9"), self.row(lrn="", last_name="UY", first_name="lea", grade="K-1"),
                      self.row(lrn="222222222222", last_name="Uy", first_name="Lea", grade="K-1"), self.row())
        self.assertEqual((r.json()["added"], r.json()["on_file"]), (1, [0, 1, 2]))
        self.stu_a.refresh_from_db(), kinder.refresh_from_db()
        self.assertEqual((self.stu_a.name, self.stu_a.grade, kinder.student_no), ("Ana Cruz", "Grade 3", "654321"))
        again = self.send(self.row())
        self.assertEqual((again.json()["added"], self.added().count()), (0, 2))

    def test_a_section_of_this_year_is_used_again(self):
        old = SchoolYear.objects.create(school=self.school_a, name="2025-2026")
        Section.objects.create(school=self.school_a, school_year=old, grade_level="Grade 7", name="Rizal")
        mine = Section.objects.create(school=self.school_a, school_year=self.year, grade_level="Grade 7", name="Rizal")
        r = self.send(self.row(section="rizal"), self.row(lrn="111111111112", section="Mabini"), self.row(lrn="111111111113", section="mabini"))
        self.assertEqual(r.json()["new_sections"], ["Grade 7 Mabini"])
        self.assertEqual(self.added().get(student_no="111111111111").section, mine)
        self.assertEqual(self.year.sections.count(), 2)

    def test_one_wrong_line_stops_the_whole_list(self):
        for bad in ({"lrn": "12"}, {"lrn": ""}, {"last_name": ""}, {"grade": "Grade 13"}, {"birth_date": "31/12/2014"}, {"sex": "X"}, {"guardian_phone": "call me"}, {"lrn": "111111111111"}):
            r = self.send(self.row(), self.row(**{"lrn": "111111111112", **bad}))
            self.assertEqual((r.status_code, [p["row"] for p in r.json()["problems"]]), (400, [1]), bad)
        self.assertFalse(self.added().exists())
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(self.send(*[self.row()] * 2001).status_code, 400)

    def test_kindergarten_without_an_lrn_gets_a_number(self):
        self.send(self.row(lrn="", grade="K-2", birth_date="3/4/2020"))
        s = self.added().get()
        self.assertRegex(s.student_no, r"^[0-9]{6}$")
        self.assertEqual((s.details.lrn, str(s.details.birth_date), s.user.email), ("", "2020-03-04", s.student_no))
        with mock.patch.object(services, "new_transaction_no", side_effect=[s.student_no, "333333"]):
            self.send(self.row(lrn="", grade="K-2"), client=self.adm_b)
        self.assertEqual(Student.objects.get(school=self.school_b, grade="K-2").user.email, "333333")  # never a number another school uses
        self.reg_a.patch(f"/api/v1/students/{s.pk}/details/", {"lrn": "5" * 12}, format="json")
        s.refresh_from_db(), s.user.refresh_from_db()
        self.assertEqual((s.student_no, s.user.email), ("5" * 12, "5" * 12))

    def test_the_school_needs_an_open_school_year(self):
        SchoolYear.objects.filter(pk=self.year.pk).update(is_closed=True)
        self.assertIn("Academics", self.send(self.row()).json()["detail"])
        self.assertFalse(self.added().exists())

    def test_only_the_school_admin_uploads_and_only_into_their_school(self):
        for client in (self.reg_a, self.client, APIClient()):
            self.assertIn(self.send(self.row(), client=client).status_code, (401, 403))
        self.send(self.row(), school=self.school_b.pk, school_id=self.school_b.pk)
        self.assertEqual(Student.objects.filter(school=self.school_b).count(), 1)

    def test_the_uploaded_students_of_one_school_never_reach_another(self):
        before = self.adm_b.get("/api/v1/school/students/").json(), self.reg_b.get("/api/v1/portal/registrar/students/").json(), self.adm_b.get("/api/v1/school/users/").json()
        r = self.adm_a.post(self.URL, {"students": [self.row(section="Rizal", school=self.school_b.pk, school_id=self.school_b.pk, school_name="School B")],
                                       "school": self.school_b.pk, "school_id": self.school_b.pk, "save": True, "consent": True}, format="json")
        self.assertEqual(r.json()["added"], 1)
        s = self.added().get()
        self.assertEqual((s.user.school, s.section.school, s.section.school_year.school), (self.school_a,) * 3)
        after = self.adm_b.get("/api/v1/school/students/").json(), self.reg_b.get("/api/v1/portal/registrar/students/").json(), self.adm_b.get("/api/v1/school/users/").json()
        self.assertEqual(before, after)
        self.assertFalse(Section.objects.filter(school=self.school_b).exists())
        for client in (self.adm_b, self.reg_b):
            self.assertEqual(client.get(f"/api/v1/students/{s.pk}/details/").status_code, 404)
        self.assertEqual(self.adm_b.patch(f"/api/v1/school/students/{s.pk}/", {"grade": "Grade 8"}, format="json").status_code, 404)
        self.assertEqual(self.adm_b.delete(f"/api/v1/school/students/{s.pk}/").status_code, 404)

    def test_a_demo_school_gets_its_own_usernames(self):
        School.objects.filter(pk=self.school_a.pk).update(is_demo=True)
        self.send(self.row(), self.row(lrn="111111111112"))
        self.assertEqual(set(self.added().values_list("user__email", flat=True)), {f"11111111111{n}.demo-{self.school_a.pk}" for n in (1, 2)})

    def test_a_large_list_does_not_ask_the_database_for_each_student(self):
        rows = [self.row(lrn=f"{n:012}", first_name=f"Ana {chr(97 + n // 26)}{chr(97 + n % 26)}", section="Rizal") for n in range(300)]
        with CaptureQueriesContext(connection) as q:
            self.assertEqual(self.send(*rows).json()["added"], 300)
        self.assertLess(len(q), 45)


class StudentPasswordTests(EnrollmentTestCase):
    def setUp(self):
        super().setUp()
        SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        self.adm_a.post(StudentUploadTests.URL, {"save": True, "consent": True, "students": [
            {"lrn": "111111111111", "last_name": "Dela Cruz", "first_name": "Maria", "grade": "Grade 7"}]}, format="json")
        self.student = Student.objects.get(student_no="111111111111")
        self.url = f"/api/v1/students/{self.student.pk}/password/"

    def log_in(self, password):
        return APIClient().post("/api/v1/auth/login/", {"email": "111111111111", "password": password}, format="json").status_code

    def test_admin_and_registrar_give_and_reset_it(self):
        self.assertNotEqual(self.log_in(""), 200)
        given = self.reg_a.post(self.url)
        self.assertEqual((given.status_code, given.json()["login"]), (200, "111111111111"))
        first = given.json()["password"]
        self.assertRegex(first, r"^delacruz-[0-9]{4}$")
        self.assertEqual(self.log_in(first), 200)
        with mock.patch("enrollment.services.secrets.randbelow", return_value=(int(first[-4:]) + 1) % 10000):
            second = self.adm_a.post(self.url).json()["password"]
        self.assertNotEqual(self.log_in(first), 200)
        self.assertEqual(self.log_in(second), 200)
        said = list(AuditEvent.objects.filter(text__startswith="The password for").order_by("pk").values_list("text", flat=True))
        self.assertEqual([("was given" in t, "was reset" in t) for t in said], [(True, False), (False, True)])
        self.assertFalse(any(p in t for t in said for p in (first, second)))

    def test_nobody_else_can(self):
        teacher = self.admin_client(make_user("t@a.example", self.school_a, "Teacher"))
        for client, code in ((self.reg_b, 404), (self.adm_b, 404), (teacher, 403), (self.client, 403), (APIClient(), 401)):
            self.assertEqual(client.post(self.url).status_code, code)
        self.student.user.refresh_from_db()
        self.assertFalse(self.student.user.has_usable_password())
        self.assertEqual(self.reg_a.post(f"/api/v1/students/{self.stu_a.pk}/password/").status_code, 400)  # no log in

    def test_an_uploaded_student_is_enrolled_for_this_year_only(self):
        me = self.admin_client(self.student.user)
        self.assertTrue(me.get("/api/v1/portal/student/enrollment/").json()["enrolled"])
        School.objects.filter(pk=self.school_a.pk).update(enrollment_year="2027-2028")
        self.assertFalse(me.get("/api/v1/portal/student/enrollment/").json()["enrolled"])


class OneActiveSchoolTests(EnrollmentTestCase):
    """An LRN is the username, so a student is active at one school at a time."""

    LRN = "111111111111"

    def setUp(self):
        super().setUp()
        for school in (self.school_a, self.school_b):
            SchoolYear.objects.create(school=school, name="2026-2027", is_current=True)
        self.assertEqual(self.upload(self.adm_a)["added"], 1)
        self.at_a = Student.objects.select_related("user").get(school=self.school_a, student_no=self.LRN)

    def upload(self, client, *more):
        rows = [{"lrn": lrn, "last_name": "Cruz", "first_name": "Maria", "grade": "Grade 7"} for lrn in (self.LRN, *more)]
        return client.post(StudentUploadTests.URL, {"save": True, "consent": True, "students": rows}, format="json").json()

    def set_status(self, client, status, path="school/students"):
        return client.patch(f"/api/v1/{path}/{self.at_a.pk}/", {"status": status}, format="json")

    def logins(self):
        self.at_a.user.refresh_from_db()
        return self.at_a.user.email, Student.objects.get(school=self.school_b, student_no=self.LRN).user.email

    def test_the_upload_skips_only_those_still_active_elsewhere(self):
        r = self.upload(self.adm_b, "222222222222")
        self.assertEqual((r["added"], r["elsewhere"], r["on_file"]), (1, [0], []))
        self.assertNotIn("School A", str(r))
        self.assertFalse(Student.objects.filter(school=self.school_b, student_no=self.LRN).exists())

    def test_a_released_student_moves_and_the_old_school_keeps_its_record(self):
        self.assertEqual(self.set_status(self.reg_a, "Inactive", "portal/registrar/students").status_code, 200)
        self.at_a.user.refresh_from_db()
        self.assertEqual(self.at_a.user.status, "Suspended")
        self.assertEqual(self.upload(self.adm_b)["added"], 1)
        self.assertEqual(self.logins(), (f"{self.LRN}-old", self.LRN))
        self.at_a.refresh_from_db()
        self.assertEqual((self.at_a.student_no, self.at_a.status), (self.LRN, "Inactive"))
        for client, path in ((self.adm_a, "school/students"), (self.reg_a, "portal/registrar/students")):  # not while the new school has them
            self.assertEqual(self.set_status(client, "Active", path).status_code, 400)
        Student.objects.filter(school=self.school_b, student_no=self.LRN).update(status="Inactive")
        self.assertEqual(self.set_status(self.adm_a, "Active").status_code, 200)
        self.assertEqual(self.logins(), (self.LRN, f"{self.LRN}-old-2"))
        self.assertNotEqual(self.at_a.user.status, "Suspended")

    def test_a_registration_waits_until_the_student_is_released(self):
        a = self.apply(self.school_b, lrn=self.LRN)  # the public form does not say who is in the system
        self.assertTrue(self.reg_b.get(f"{APPS}{a.pk}/").json()["active_elsewhere"])
        r = self.reg_b.post(f"{APPS}{a.pk}/approve/", {}, format="json")
        self.assertEqual((r.status_code, list(r.json())), (400, ["lrn"]))
        self.assertNotIn("School A", r.content.decode())
        self.set_status(self.adm_a, "Inactive")
        self.assertFalse(self.reg_b.get(f"{APPS}{a.pk}/").json()["active_elsewhere"])
        self.assertEqual(self.reg_b.post(f"{APPS}{a.pk}/approve/", {}, format="json").json()["login"], self.LRN)

    def test_an_lrn_cannot_be_corrected_to_one_active_elsewhere(self):
        self.upload(self.adm_b, "222222222222")
        s = Student.objects.get(school=self.school_b, student_no="222222222222")
        for client, path, name in ((self.adm_b, f"school/students/{s.pk}/", "student_no"), (self.reg_b, f"portal/registrar/students/{s.pk}/", "student_no"), (self.reg_b, f"students/{s.pk}/details/", "lrn")):
            self.assertEqual(list(client.patch(f"/api/v1/{path}", {name: self.LRN}, format="json").json()), [name])
        self.assertEqual(self.adm_b.patch(f"/api/v1/school/students/{s.pk}/", {"student_no": "333333333333"}, format="json").status_code, 200)
        s = Student.objects.select_related("details", "user").get(pk=s.pk)
        self.assertEqual((s.details.lrn, s.user.email), ("333333333333",) * 2)

    def test_suspended_trashed_and_demo_schools_hold_nobody_back(self):
        for change in ({"status": "Suspended"}, {"deleted_at": timezone.now()}):
            with self.subTest(change), transaction.atomic():
                School.objects.filter(pk=self.school_a.pk).update(**change)
                self.assertEqual(self.upload(self.adm_b)["added"], 1)
                self.assertEqual(self.logins(), (f"{self.LRN}-old", self.LRN))
                transaction.set_rollback(True)
        School.objects.filter(pk=self.school_b.pk).update(is_demo=True)
        self.assertEqual(self.upload(self.adm_b)["added"], 1)
        self.assertEqual(self.logins(), (self.LRN, f"{self.LRN}.demo-{self.school_b.pk}"))

    def test_only_the_super_admin_finds_and_releases_an_lrn(self):
        root = self.admin_client(User.objects.create_superuser(email="root@x.example", password="x-pass-12345", name="Root"))
        find, release = f"/api/v1/student-lrns/?lrn={self.LRN}", f"/api/v1/student-lrns/{self.at_a.pk}/release/"
        for client in (self.adm_a, self.reg_b, APIClient()):
            self.assertIn(client.get(find).status_code, (401, 403))
            self.assertIn(client.post(release).status_code, (401, 403))
        self.assertEqual([(x["id"], x["school_name"], x["status"]) for x in root.get(find).json()], [(self.at_a.pk, self.school_a.name, "Active")])
        self.assertEqual(root.get("/api/v1/student-lrns/?lrn=12").status_code, 400)
        self.assertEqual(root.post(release).status_code, 204)
        self.at_a.refresh_from_db(), self.at_a.user.refresh_from_db()
        self.assertEqual((self.at_a.status, self.at_a.user.status), ("Inactive", "Suspended"))
        self.assertTrue(AuditEvent.objects.filter(school=self.school_a, text__contains="made Inactive").exists())
        self.assertEqual(self.upload(self.adm_b)["added"], 1)

    def test_nobody_else_may_type_a_username_like_an_lrn(self):
        body = {"name": "Pat Lim", "first_name": "Pat", "last_name": "Lim", "email": "999999999999", "password": "typed-by-admin-1", "role": "Parent"}
        self.assertEqual(list(self.adm_a.post("/api/v1/school/users/", body, format="json").json()), ["email"])
        r = self.adm_a.patch(f"/api/v1/school/users/{self.at_a.user_id}/", {"email": self.LRN}, format="json")  # the student's own
        self.assertNotIn("email", r.json() if r.status_code == 400 else {})
