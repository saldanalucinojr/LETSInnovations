from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APIClient

from accounts import tests as base
from academics.models import SchoolYear
from cashier import selectors
from cashier.models import Payment, PaymentLine, Student
from enrollment.models import StudentDetails
from enrollment.services import save_details



class CashierTestCase(base.ApiTestCase):
    def setUp(self):
        super().setUp()
        self.cashier_a = base.make_user("cash@a.example", self.school_a, "Cashier")
        self.cashier_b = base.make_user("cash@b.example", self.school_b, "Cashier")
        self.stu_a = Student.objects.create(school=self.school_a, student_no="A-001", name="Ana Cruz", grade="Grade 3")
        self.stu_b = Student.objects.create(school=self.school_b, student_no="B-001", name="Ben Diaz")
        base.sign_in_as(self.client, self.cashier_a)

    def pay(self, student=None, category="Tuition Fee", amount="1500.50", items=None, **kw):
        items = items if items is not None else [{"category": category, "amount": amount}]
        return self.client.post("/api/v1/cashier/payments/", {"student": (student or self.stu_a).pk, "items": items, "method": "Cash", **kw}, format="json")

    def make_payment(self, school, student, user, receipt_no, category="Textbooks", amount=5):
        payment = Payment.objects.create(school=school, student=student, receipt_no=receipt_no, amount=amount, received_by=user)
        PaymentLine.objects.create(payment=payment, category=category, amount=amount)
        return payment

    def admin_client(self, user):
        client = APIClient()
        base.sign_in_as(client, user)
        return client


class AccessTests(CashierTestCase):
    urls = ["/api/v1/cashier/summary/", "/api/v1/cashier/students/", "/api/v1/cashier/payments/", "/api/v1/cashier/report/?start=2026-01-01&end=2026-01-02"]

    def test_anonymous_rejected(self):
        for url in self.urls:
            self.assertEqual(APIClient().get(url).status_code, 401, url)

    def test_only_cashiers_can_use_it(self):
        for user in (self.admin_a, self.super_admin, base.make_user("reg@a.example", self.school_a, "Registrar")):
            client = APIClient()
            base.sign_in_as(client, user)
            for url in self.urls:
                self.assertEqual(client.get(url).status_code, 403, (user.email, url))

    def test_cashier_cannot_use_admin_apis(self):
        for url in ("/api/v1/school/users/", "/api/v1/users/", "/api/v1/schools/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_cashier_logs_in_and_first_login_activates(self):
        invited = base.make_user("new.cash@a.example", self.school_a, "Cashier", status="Invited")
        r = APIClient().post("/api/v1/auth/login/", {"email": "new.cash@a.example", "password": base.PASSWORD}, format="json")
        self.assertEqual((r.status_code, r.json()["role"]), (200, "Cashier"))
        invited.refresh_from_db()
        self.assertEqual(invited.status, "Active")


class TenantIsolationTests(CashierTestCase):
    def test_lists_only_own_school(self):
        self.assertEqual([s["student_no"] for s in self.client.get("/api/v1/cashier/students/").json()], ["A-001"])
        self.pay()
        base_b = self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1)
        ids = [p["id"] for p in self.client.get("/api/v1/cashier/payments/").json()]
        self.assertNotIn(base_b.pk, ids)
        self.assertEqual(len(ids), 1)

    def test_cannot_take_payment_for_another_schools_student(self):
        r = self.pay(student=self.stu_b)
        self.assertEqual(r.status_code, 400)
        self.assertIn("student", r.json())
        self.assertFalse(Payment.objects.filter(student=self.stu_b).exists())

    def test_cannot_edit_or_void_another_schools_records(self):
        other = self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1)
        self.assertEqual(self.client.patch(f"/api/v1/cashier/students/{self.stu_b.pk}/", {"name": "Hacked"}, format="json").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/cashier/payments/{other.pk}/void/", {"reason": "x"}, format="json").status_code, 404)
        other.refresh_from_db()
        self.assertEqual(other.status, "Posted")

    def test_filtering_payments_by_another_schools_student_returns_nothing(self):
        self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1)
        self.assertEqual(self.client.get(f"/api/v1/cashier/payments/?student={self.stu_b.pk}").json(), [])

    def test_same_student_number_may_exist_in_two_schools(self):
        self.assertEqual(Student.objects.create(school=self.school_b, student_no="A-001", name="Dee").student_no, self.stu_a.student_no)

    def test_nobody_can_add_a_student_without_the_registration_form(self):
        reg = self.admin_client(base.make_user("regi@a.example", self.school_a, "Registrar"))
        for client, url in ((self.client, "cashier/students/"), (self.admin_client(self.admin_a), "school/students/"), (reg, "portal/registrar/students/")):
            r = client.post(f"/api/v1/{url}", {"student_no": "A-009", "name": "No"}, format="json")
            self.assertEqual(r.status_code, 405, url)
        self.assertFalse(Student.objects.filter(student_no="A-009").exists())

    def test_summary_counts_only_own_school(self):
        self.pay()
        self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1, amount=999)
        body = self.client.get("/api/v1/cashier/summary/").json()
        self.assertEqual((body["school"], Decimal(body["today"]["total"]), body["today"]["count"]), ("School A", Decimal("1500.50"), 1))


class StudentTests(CashierTestCase):
    def test_edit_and_duplicate_number(self):
        admin = self.admin_client(self.admin_a)
        sid = Student.objects.create(school=self.school_a, student_no="A-002", name="Cy Lim", grade="Grade 5").pk
        dup = admin.patch(f"/api/v1/school/students/{sid}/", {"student_no": "a-001"}, format="json")
        self.assertEqual((dup.status_code, list(dup.json())), (400, ["student_no"]))
        self.assertEqual(self.client.patch(f"/api/v1/cashier/students/{sid}/", {"student_no": "A-002", "grade": "Grade 6"}, format="json").json()["grade"], "Grade 6")
        self.assertEqual(self.client.patch(f"/api/v1/cashier/students/{sid}/", {"student_no": "A-001"}, format="json").status_code, 400)

    def test_search_and_total_paid(self):
        self.pay()
        self.pay(amount="10.00", category="School Uniform")
        rows = self.client.get("/api/v1/cashier/students/?q=cruz").json()
        self.assertEqual((len(rows), rows[0]["total_paid"]), (1, "1510.50"))
        self.assertEqual(self.client.get("/api/v1/cashier/students/?q=zzz").json(), [])

    def test_inactive_student_cannot_pay(self):
        self.client.patch(f"/api/v1/cashier/students/{self.stu_a.pk}/", {"status": "Inactive"}, format="json")
        self.assertEqual(self.pay().status_code, 400)


class StudentNamePartsTests(CashierTestCase):
    urls = (("/api/v1/school/students/", "admin"), ("/api/v1/portal/registrar/students/", "registrar"))

    def test_admin_and_registrar_store_the_parts_and_contact_number(self):
        users = {"admin": self.admin_a, "registrar": base.make_user("reg@a.example", self.school_a, "Registrar")}
        for n, (url, who) in enumerate(self.urls):
            client = self.admin_client(users[who])
            s = Student.objects.create(school=self.school_a, student_no=f"N-{n}", name="Old Name")
            r = client.patch(f"{url}{s.pk}/", {"first_name": "Maria", "middle_name": "dizon", "last_name": "Santos", "contact_number": "+63 912 345 6789"}, format="json")
            self.assertEqual(r.status_code, 200, r.content)
            s.refresh_from_db()
            self.assertEqual((s.name, s.first_name, s.middle_name, s.last_name, s.contact_number), ("Santos, Maria dizon", "Maria", "dizon", "Santos", "+63 912 345 6789"))
            self.assertIn("contact_number", client.patch(f"{url}{s.pk}/", {"contact_number": "call me"}, format="json").json())
            self.assertIn("last_name", client.patch(f"{url}{s.pk}/", {"first_name": "Mia"}, format="json").json())

    def test_a_typed_full_name_clears_stale_parts(self):
        Student.objects.filter(pk=self.stu_a.pk).update(first_name="Ana", last_name="Cruz")
        r = self.client.patch(f"/api/v1/cashier/students/{self.stu_a.pk}/", {"name": "Ana Reyes"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.stu_a.refresh_from_db()
        self.assertEqual((self.stu_a.name, self.stu_a.first_name, self.stu_a.last_name), ("Ana Reyes", "", ""))


class PaymentTests(CashierTestCase):
    def test_post_payment_numbers_receipts_per_school(self):
        first, second = self.pay().json(), self.pay().json()
        self.assertEqual((first["receipt"], second["receipt"]), ("R-000001", "R-000002"))
        self.assertEqual((first["status"], first["received_by"], first["student_name"]), ("Posted", "cash", "Ana Cruz"))
        other = APIClient()
        base.sign_in_as(other, self.cashier_b)
        self.assertEqual(other.post("/api/v1/cashier/payments/", {"student": self.stu_b.pk, "items": [{"category": "Textbooks", "amount": "5"}]}, format="json").json()["receipt"], "R-000001")

    def test_rejects_bad_amounts_categories_and_methods(self):
        for bad in ({"amount": "0"}, {"amount": "-5"}, {"amount": "abc"}, {"amount": "1.234"}, {"amount": "99999999999"},
                    {"category": "Gift"}, {"method": "Barter"}, {"items": []}, {"items": [{"category": "Textbooks"}]},
                    {"items": [{"category": "Textbooks", "amount": "1"}] * 21}):
            r = self.pay(**bad)
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(Payment.objects.count(), 0)

    def test_every_category_works(self):
        for c in Payment.Category.values:
            self.assertEqual(self.pay(category=c).status_code, 201, c)

    def test_void_keeps_the_record_and_leaves_the_total(self):
        pid = self.pay().json()["id"]
        r = self.client.post(f"/api/v1/cashier/payments/{pid}/void/", {"reason": "Wrong student"}, format="json")
        self.assertEqual((r.status_code, r.json()["status"], r.json()["void_reason"]), (200, "Voided", "Wrong student"))
        payment = Payment.objects.get(pk=pid)
        self.assertEqual((payment.voided_by_id, payment.voided_at is not None), (self.cashier_a.pk, True))
        self.assertEqual(self.client.get("/api/v1/cashier/students/").json()[0]["total_paid"], "0.00")
        self.assertEqual(self.client.get("/api/v1/cashier/summary/").json()["today"]["count"], 0)
        again = self.client.post(f"/api/v1/cashier/payments/{pid}/void/", {"reason": "Again"}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_void_needs_a_reason_and_shows_in_school_activity(self):
        pid = self.pay().json()["id"]
        self.assertEqual(self.client.post(f"/api/v1/cashier/payments/{pid}/void/", {}, format="json").status_code, 400)
        self.client.post(f"/api/v1/cashier/payments/{pid}/void/", {"reason": "Typo"}, format="json")
        admin = APIClient()
        base.sign_in_as(admin, self.admin_a)
        self.assertIn("Receipt R-000001 for Ana Cruz was voided: Typo", [e["text"] for e in admin.get("/api/v1/school/activity/").json()])

    def test_filters(self):
        self.pay(category="Textbooks")
        self.pay(category="School Uniform")
        self.assertEqual([p["items"][0]["category"] for p in self.client.get("/api/v1/cashier/payments/?category=Textbooks").json()], ["Textbooks"])
        self.assertEqual(len(self.client.get(f"/api/v1/cashier/payments/?student={self.stu_a.pk}").json()), 2)

    def test_reference_is_kept_except_for_cash(self):
        line = [{"category": "Textbooks", "amount": "5"}]
        for method, kept in (("GCash", "9012 345 678"), ("Cash", "")):
            r = self.client.post("/api/v1/cashier/payments/", {"student": self.stu_a.pk, "items": line, "method": method, "reference": "9012 345 678"}, format="json")
            self.assertEqual((r.status_code, r.json()["reference"]), (201, kept), method)

    def test_summary_gives_the_receipt_header_of_own_school(self):
        school = self.stu_a.school
        school.address, school.city, school.tin = "1 Rizal St.", "Pasig", "123-456-789"
        school.save()
        body = self.client.get("/api/v1/cashier/summary/").json()
        self.assertEqual((body["school"], body["address"], body["tin"]), (school.name, "1 Rizal St., Pasig", "123-456-789"))

    def test_summary_by_category(self):
        self.pay(category="Textbooks", amount="20.00")
        cats = {c["category"]: c for c in self.client.get("/api/v1/cashier/summary/").json()["today"]["by_category"]}
        self.assertEqual((cats["Textbooks"]["total"], cats["Textbooks"]["count"], cats["School Uniform"]["count"]), ("20.00", 1, 0))

    def test_writes_need_csrf(self):
        strict = APIClient(enforce_csrf_checks=True)
        base.sign_in_as(strict, self.cashier_a)
        self.assertEqual(strict.post("/api/v1/cashier/payments/", {"student": self.stu_a.pk, "items": [{"category": "Textbooks", "amount": "5"}]}, format="json").status_code, 403)


class MultiItemTests(CashierTestCase):
    ITEMS = [
        {"category": "Tuition Fee", "amount": "6250.00"},
        {"category": "School Uniform", "description": "PE shirt", "amount": "850.50"},
        {"category": "Textbooks", "amount": "1800.00"},
    ]

    def test_one_receipt_holds_several_items_and_a_total(self):
        r = self.pay(items=self.ITEMS)
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual((body["receipt"], body["amount"], len(body["items"])), ("R-000001", "8900.50", 3))
        self.assertEqual([(i["category"], i["description"], i["amount"]) for i in body["items"]][1], ("School Uniform", "PE shirt", "850.50"))
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentLine.objects.count(), 3)

    def test_total_paid_and_today_summary_use_every_line(self):
        self.pay(items=self.ITEMS)
        self.assertEqual(self.client.get("/api/v1/cashier/students/").json()[0]["total_paid"], "8900.50")
        today = self.client.get("/api/v1/cashier/summary/").json()["today"]
        cats = {c["category"]: c for c in today["by_category"]}
        self.assertEqual((today["total"], today["count"], cats["School Uniform"]["total"], cats["Other"]["count"]), ("8900.50", 1, "850.50", 0))

    def test_same_category_twice_is_allowed_and_totals_add_up(self):
        r = self.pay(items=[{"category": "School Uniform", "description": "PE shirt", "amount": "400"}, {"category": "School Uniform", "description": "School skirt", "amount": "600"}])
        self.assertEqual(r.json()["amount"], "1000.00")

    def test_a_bad_item_rejects_the_whole_receipt_and_burns_no_receipt_number(self):
        bad = self.pay(items=[{"category": "Textbooks", "amount": "10"}, {"category": "Textbooks", "amount": "0"}])
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(self.pay().json()["receipt"], "R-000001")

    def test_void_takes_out_the_whole_receipt_and_category_filter_finds_it(self):
        pid = self.pay(items=self.ITEMS).json()["id"]
        self.assertEqual(len(self.client.get("/api/v1/cashier/payments/?category=School Uniform").json()), 1)
        self.assertEqual(self.client.get("/api/v1/cashier/payments/?category=Other").json(), [])
        self.client.post(f"/api/v1/cashier/payments/{pid}/void/", {"reason": "Wrong student"}, format="json")
        self.assertEqual(self.client.get("/api/v1/cashier/summary/").json()["today"]["total"], "0.00")
        self.assertEqual(self.client.get("/api/v1/cashier/students/").json()[0]["total_paid"], "0.00")


class MonthSummaryTests(CashierTestCase):
    def test_month_summary_totals_series_and_isolation(self):
        from django.utils import timezone

        self.pay(items=[{"category": "Textbooks", "amount": "100"}, {"category": "School Uniform", "amount": "50.50"}])
        gone = self.pay(amount="999").json()["id"]
        self.client.post(f"/api/v1/cashier/payments/{gone}/void/", {"reason": "x"}, format="json")
        self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1, amount=7777)
        m = self.client.get("/api/v1/cashier/summary/").json()["month"]
        self.assertEqual((m["total"], m["count"], m["voided"], m["last_total"], m["active_students"]), ("150.50", 1, 1, "0.00", 1))
        self.assertEqual(len(m["year"]), 12)
        self.assertEqual(m["year"][timezone.localdate().month - 1], "150.50")
        self.assertEqual({c["category"]: c["total"] for c in m["by_category"]}["Textbooks"], "100.00")


class SchoolAdminReadTests(CashierTestCase):
    """The school admin sees the school's students and money, never another school's, and cannot change them."""

    def setUp(self):
        super().setUp()
        self.make_payment(self.school_a, self.stu_a, self.cashier_a, 1, amount=100)
        self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1, amount=999)
        self.admin_b = base.make_user("admin@b.example", self.school_b, "School admin")

    def as_user(self, user):
        client = APIClient()
        base.sign_in_as(client, user)
        return client

    def test_each_school_admin_sees_only_their_own_school(self):
        a, b = self.as_user(self.admin_a), self.as_user(self.admin_b)
        self.assertEqual([s["name"] for s in a.get("/api/v1/school/students/").json()], ["Ana Cruz"])
        self.assertEqual([s["name"] for s in b.get("/api/v1/school/students/").json()], ["Ben Diaz"])
        self.assertEqual([p["amount"] for p in a.get("/api/v1/school/payments/").json()], ["100.00"])
        self.assertEqual([p["amount"] for p in b.get("/api/v1/school/payments/").json()], ["999.00"])
        self.assertEqual(a.get("/api/v1/school/summary/").json()["month"]["total"], "100.00")
        self.assertEqual(b.get("/api/v1/school/summary/").json()["month"]["total"], "999.00")

    def test_admin_edits_and_suspends_a_student_and_their_login(self):
        from accounts.services import create_school_user
        login = create_school_user(actor=self.admin_a, name="Ana Cruz", email="ana.login", school=self.school_a, role="Student", password="Typed-By-Admin-1")
        self.stu_a.user = login
        self.stu_a.save()
        a = self.as_user(self.admin_a)
        url = f"/api/v1/school/students/{self.stu_a.pk}/"
        r = a.patch(url, {"grade": "Grade 4"}, format="json")
        self.assertEqual((r.status_code, r.json()["grade"]), (200, "Grade 4"))
        self.assertEqual(a.patch(url, {"status": "Inactive"}, format="json").json()["status"], "Inactive")
        login.refresh_from_db()
        self.assertEqual(login.status, "Suspended")
        a.patch(url, {"status": "Active"}, format="json")
        login.refresh_from_db()
        self.assertNotEqual(login.status, "Suspended")

    def test_admin_cannot_touch_another_schools_student(self):
        a = self.as_user(self.admin_a)
        url = f"/api/v1/school/students/{self.stu_b.pk}/"
        self.assertEqual(a.patch(url, {"grade": "X"}, format="json").status_code, 404)
        self.assertEqual(a.delete(url).status_code, 404)

    def test_delete_refused_with_receipts_allowed_without(self):
        a = self.as_user(self.admin_a)
        self.assertEqual(a.delete(f"/api/v1/school/students/{self.stu_a.pk}/").status_code, 400)  # has the 100.00 receipt
        clean = Student.objects.create(school=self.school_a, student_no="Z-1", name="Zed")
        self.assertEqual(a.delete(f"/api/v1/school/students/{clean.pk}/").status_code, 204)
        self.assertFalse(Student.objects.filter(pk=clean.pk).exists())

    def test_cashier_cannot_use_the_admin_student_route(self):
        self.assertEqual(self.as_user(self.cashier_a).patch(f"/api/v1/school/students/{self.stu_a.pk}/", {"grade": "X"}, format="json").status_code, 403)

    def test_search_stays_inside_the_school(self):
        a = self.as_user(self.admin_a)
        self.assertEqual(a.get("/api/v1/school/students/?q=Ben").json(), [])

    def test_cashiers_and_super_admins_do_not_use_these_routes(self):
        for user in (self.cashier_a, self.super_admin):
            client = self.as_user(user)
            for url in ("/api/v1/school/students/", "/api/v1/school/payments/", "/api/v1/school/summary/"):
                self.assertEqual(client.get(url).status_code, 403, (user.email, url))

    def test_the_school_admin_cannot_write_students_or_payments(self):
        a = self.as_user(self.admin_a)
        a.get("/api/v1/auth/csrf/")
        header = {"HTTP_X_CSRFTOKEN": a.cookies["csrftoken"].value}
        self.assertEqual(a.post("/api/v1/school/payments/", {}, format="json", **header).status_code, 405)
        self.assertEqual(a.patch("/api/v1/school/students/", {}, format="json", **header).status_code, 405)
        self.assertEqual(Payment.objects.filter(school=self.school_a).count(), 1)


class RolesAndPortalTests(CashierTestCase):
    """School admins add teachers, students and parents. Each logs in to a dashboard that shows only their own records."""

    def setUp(self):
        super().setUp()
        self.admin = APIClient()
        base.sign_in_as(self.admin, self.admin_a)
        self.admin.get("/api/v1/auth/csrf/")
        self.h = {"HTTP_X_CSRFTOKEN": self.admin.cookies["csrftoken"].value}

    def test_a_students_login_opens_the_student_dashboard(self):
        from . import services

        student = Student.objects.create(school=self.school_a, student_no="A-100", name="Lia Ramos", grade="Grade 2")
        services.give_login(actor=self.admin_a, student=student, username="lia.ramos", password="Typed-By-Admin-1")
        login = APIClient().post("/api/v1/auth/login/", {"email": "lia.ramos", "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual((login.status_code, login.json()["role"]), (200, "Student"))
        self.make_payment(self.school_a, student, self.cashier_a, 9, amount=40)
        me = APIClient()
        base.sign_in_as(me, student.user)
        body = me.get("/api/v1/portal/student/").json()
        self.assertEqual((body["name"], len(body["payments"])), ("Lia Ramos", 1))
        self.assertEqual(me.get("/api/v1/portal/children/").status_code, 403)
        self.assertEqual(me.get("/api/v1/school/students/").status_code, 403)

    def test_admin_adds_teacher_and_a_parent_who_sees_only_their_children(self):
        t = self.admin.post("/api/v1/school/users/", {"name": "Mr T", "email": "mr.t", "role": "Teacher", "password": "Typed-By-Admin-1", "employee": {"emergency_name": "Rosa Cruz", "emergency_relationship": "Mother", "emergency_phone": "0917 123 4567", "birth_date": "1990-05-01", "sex": "Female", "civil_status": "Single", "address": "9 Pine St", "barangay": "Lahug", "city": "Cebu City", "province": "Cebu"}}, format="json", **self.h)
        self.assertEqual(t.status_code, 201)
        extra = Student.objects.create(school=self.school_a, student_no="A-9", name="Other Kid")
        p = self.admin.post("/api/v1/school/users/", {"name": "Mom", "email": "mom", "role": "Parent", "password": "Typed-By-Admin-1", "students": [self.stu_a.pk, self.stu_b.pk]}, format="json", **self.h)
        self.assertEqual(p.status_code, 201, p.content)
        mom = APIClient()
        base.sign_in_as(mom, base.User.objects.get(email="mom"))
        kids = mom.get("/api/v1/portal/children/")
        self.assertEqual(kids.status_code, 200, kids.content)
        kids = kids.json()
        self.assertEqual([k["name"] for k in kids], ["Ana Cruz"])  # school B's student is never linked
        self.assertEqual(Student.objects.get(pk=self.stu_b.pk).parent_id, None)
        self.assertEqual(Student.objects.get(pk=extra.pk).parent_id, None)

    def test_teacher_logs_in_but_has_no_data_routes(self):
        base.make_user("teach@a.example", self.school_a, "Teacher")
        r = APIClient().post("/api/v1/auth/login/", {"email": "teach@a.example", "password": base.PASSWORD}, format="json")
        self.assertEqual((r.status_code, r.json()["role"]), (200, "Teacher"))

    def test_admin_resets_own_school_users_only(self):
        teacher = base.make_user("tt@a.example", self.school_a, "Teacher")
        other = base.make_user("tt@b.example", self.school_b, "Teacher")
        reset = lambda user, password="Typed-By-Admin-1": self.admin.post(f"/api/v1/school/users/{user.pk}/password/", {"password": password}, format="json", **self.h).status_code
        self.assertEqual([reset(teacher, "short"), reset(teacher), reset(other), reset(self.admin_a)], [400, 204, 404, 400])
        teacher.refresh_from_db(), other.refresh_from_db()
        self.assertEqual([u.check_password("Typed-By-Admin-1") for u in (teacher, other)], [True, False])


class TeacherPortalTests(CashierTestCase):
    def test_teacher_sees_own_school_students_without_money_or_logins(self):
        teacher = base.make_user("tt@a.example", self.school_a, "Teacher")
        self.make_payment(self.school_a, self.stu_a, self.cashier_a, 5, amount=70)
        from academics.models import SchoolYear, Section

        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        section = Section.objects.create(school=self.school_a, school_year=year, grade_level="Grade 3", name="Rose", adviser=teacher)
        Student.objects.filter(pk=self.stu_a.pk).update(section=section)  # only the adviser's section is visible; Ben has none
        client = APIClient()
        base.sign_in_as(client, teacher)
        rows = client.get("/api/v1/portal/teacher/students/").json()
        self.assertEqual([r["name"] for r in rows], ["Ana Cruz"])
        self.assertTrue({"total_paid", "login", "user_id", "parent"}.isdisjoint(rows[0]))
        self.assertEqual(client.get("/api/v1/portal/teacher/students/?q=Ben").json(), [])

    def test_other_roles_cannot_use_the_teacher_route(self):
        for user in (self.cashier_a, self.admin_a, base.make_user("s@a.example", self.school_a, "Student")):
            client = APIClient()
            base.sign_in_as(client, user)
            self.assertEqual(client.get("/api/v1/portal/teacher/students/").status_code, 403, user.email)


class RegistrarPortalTests(CashierTestCase):
    def setUp(self):
        super().setUp()
        self.reg = APIClient()
        base.sign_in_as(self.reg, base.make_user("regi@a.example", self.school_a, "Registrar"))
        self.reg.get("/api/v1/auth/csrf/")
        self.h = {"HTTP_X_CSRFTOKEN": self.reg.cookies["csrftoken"].value}

    def test_registrar_adds_a_parent_for_own_students_only_and_no_other_role(self):
        url = "/api/v1/portal/registrar/parents/"
        mine = {"id": Student.objects.create(school=self.school_a, student_no="P-1", name="Kid Here").pk}
        other = Student.objects.create(school=self.school_b, student_no="P-2", name="Kid There")
        body = {"first_name": "Pat", "last_name": "Cruz", "email": "pat.cruz", "password": "Typed-By-Admin-1", "role": "Cashier", "students": [mine["id"], other.pk]}
        r = self.reg.post(url, body, format="json", **self.h)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["role"], "Parent")  # the role sent by the client is ignored
        self.assertTrue(base.User.objects.get(email="pat.cruz").check_password("Typed-By-Admin-1"))
        self.assertEqual(Student.objects.get(pk=mine["id"]).parent_id, r.json()["id"])
        other.refresh_from_db()
        self.assertIsNone(other.parent_id)
        listed = self.reg.get("/api/v1/portal/registrar/students/").json()
        self.assertIn(r.json()["id"], [s["parent"] for s in listed])
        self.assertEqual(self.admin_client(self.admin_a).post(url, {**body, "email": "x.y"}, format="json").status_code, 403)

    def test_registrar_edits_students_in_own_school_without_seeing_money(self):
        new = Student.objects.create(school=self.school_a, student_no="A-50", name="New Kid", grade="Grade 1")
        up = self.reg.patch(f"/api/v1/portal/registrar/students/{new.pk}/", {"grade": "Grade 2"}, format="json", **self.h)
        self.assertEqual((up.status_code, up.json()["grade"]), (200, "Grade 2"))
        self.assertTrue({"total_paid", "login"}.isdisjoint(up.json()))
        self.assertEqual(self.reg.patch(f"/api/v1/portal/registrar/students/{new.pk}/", {"student_no": "a-001"}, format="json", **self.h).status_code, 400)

    def test_registrar_moves_a_returning_student_up_a_grade_and_only_the_grade_changes(self):
        from academics.models import SchoolYear, Section

        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        g3 = Section.objects.create(school=self.school_a, school_year=year, grade_level="Grade 3", name="Rose")
        Student.objects.filter(pk=self.stu_a.pk).update(section=g3, guardian_name="Mom")
        url = f"/api/v1/portal/registrar/students/{self.stu_a.pk}/grade/"
        r = self.reg.patch(url, {"grade": "Grade 4"}, format="json", **self.h)
        self.assertEqual((r.status_code, r.json()["grade"], r.json()["section_cleared"]), (200, "Grade 4", True))
        s = Student.objects.get(pk=self.stu_a.pk)
        self.assertEqual((s.grade, s.section_id, s.guardian_name, s.name), ("Grade 4", None, "Mom", "Ana Cruz"))
        self.assertEqual(self.reg.patch(url, {"grade": "Grade 9 and a half"}, format="json", **self.h).status_code, 400)
        self.assertEqual(self.reg.patch(url, {}, format="json", **self.h).status_code, 400)
        Student.objects.filter(pk=self.stu_a.pk).update(section=Section.objects.create(school=self.school_a, school_year=year, grade_level="Grade 4", name="Lily"))
        self.assertFalse(self.reg.patch(url, {"grade": "Grade 4"}, format="json", **self.h).json()["section_cleared"])  # same grade keeps the section
        self.assertEqual(self.reg.patch(f"/api/v1/portal/registrar/students/{self.stu_b.pk}/grade/", {"grade": "Grade 4"}, format="json", **self.h).status_code, 404)

    def test_registrar_cannot_touch_another_schools_student(self):
        r = self.reg.patch(f"/api/v1/portal/registrar/students/{self.stu_b.pk}/", {"name": "Hacked"}, format="json", **self.h)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(Student.objects.get(pk=self.stu_b.pk).name, "Ben Diaz")
        self.assertEqual([x["name"] for x in self.reg.get("/api/v1/portal/registrar/students/").json()], ["Ana Cruz"])

    def test_other_roles_cannot_use_registrar_routes(self):
        for user in (self.cashier_a, self.admin_a, base.make_user("t@a.example", self.school_a, "Teacher")):
            client = APIClient()
            base.sign_in_as(client, user)
            self.assertEqual(client.get("/api/v1/portal/registrar/students/").status_code, 403, user.email)


class GradeChangeClearsSectionTests(CashierTestCase):
    def test_changing_only_the_grade_clears_a_section_of_the_old_grade_and_grade_must_be_real(self):
        from academics.models import SchoolYear, Section

        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        sec = Section.objects.create(school=self.school_a, school_year=year, grade_level="Grade 7", name="Rose")
        student = Student.objects.create(school=self.school_a, student_no="77", name="Seven", grade="Grade 7", section=sec)
        url = f"/api/v1/school/students/{student.pk}/"
        admin = self.admin_client(self.admin_a)
        self.assertEqual(admin.patch(url, {"grade": "Grade 99"}, format="json").status_code, 400)
        self.assertEqual(admin.patch(url, {"grade": "Grade 8"}, format="json").status_code, 200)
        student.refresh_from_db()
        self.assertEqual((student.grade, student.section_id), ("Grade 8", None))

    def test_guardian_phone_must_look_like_a_phone_number(self):
        admin = self.admin_client(self.admin_a)
        save = lambda phone: admin.patch(f"/api/v1/school/students/{self.stu_a.pk}/", {"guardian_phone": phone}, format="json").status_code
        self.assertEqual((save("abc!!"), save("+63 912 345 6789"), save("")), (400, 200, 200))


class ReportTests(CashierTestCase):
    URL = "/api/v1/cashier/report/"

    def day(self, offset=0):
        from django.utils import timezone
        return (timezone.localdate() + timezone.timedelta(days=offset)).isoformat()

    def test_totals_count_posted_receipts_only_and_split_by_method_and_type(self):
        self.pay(amount="100.00", category="Library Fee")
        self.pay(amount="50.00", category="PE Uniform", method="GCash")
        gone = self.pay(amount="999.00").json()
        self.client.post(f"/api/v1/cashier/payments/{gone['id']}/void/", {"reason": "typo"}, format="json")
        r = self.client.get(f"{self.URL}?start={self.day()}&end={self.day()}").json()
        self.assertEqual((r["total"], r["count"], r["voided"], len(r["payments"])), ("150.00", 2, 1, 3))
        self.assertEqual({m["method"]: m["total"] for m in r["by_method"]}, {"Cash": "100.00", "GCash": "50.00"})
        self.assertEqual({c["category"]: c["total"] for c in r["by_category"]}, {"Library Fee": "100.00", "PE Uniform": "50.00"})

    def test_period_leaves_out_other_days(self):
        self.pay(amount="10.00")
        self.assertEqual(self.client.get(f"{self.URL}?start={self.day(-5)}&end={self.day(-1)}").json()["count"], 0)
        self.assertEqual(self.client.get(f"{self.URL}?start={self.day(-5)}&end={self.day(1)}").json()["count"], 1)

    def test_a_day_is_a_philippine_day(self):
        from datetime import datetime, timezone as dt
        from .models import Payment
        for hour, amount in ((15, "10.00"), (16, "20.00")):  # 23:00 and 00:00 the next day in Manila
            pk = self.pay(amount=amount).json()["id"]
            Payment.objects.filter(pk=pk).update(created_at=datetime(2026, 12, 26, hour, 17, tzinfo=dt.utc))
        total = lambda day: self.client.get(f"{self.URL}?start={day}&end={day}").json()["total"]
        self.assertEqual((total("2026-12-26"), total("2026-12-27")), ("10.00", "20.00"))

    def test_bad_periods_are_refused(self):
        for q in ("", "?start=x&end=y", f"?start={self.day(1)}&end={self.day()}", f"?start={self.day(-400)}&end={self.day()}"):
            self.assertEqual(self.client.get(self.URL + q).status_code, 400, q)

    def test_another_school_never_appears(self):
        self.make_payment(self.school_b, self.stu_b, self.cashier_b, 1, amount=77)
        r = self.client.get(f"{self.URL}?start={self.day(-1)}&end={self.day(1)}").json()
        self.assertEqual((r["count"], r["payments"]), (0, []))


class SchoolReportDownloadTests(CashierTestCase):
    report = "/api/v1/school/reports/collections/?start=2000-01-01&end=2000-01-31"
    students = "/api/v1/school/reports/students/"

    def test_admin_reads_own_school_only_and_personal_details_only_when_asked(self):
        admin = self.admin_client(self.admin_a)
        self.assertEqual(admin.get(self.report).json()["count"], 0)
        rows = admin.get(self.students).json()["students"]
        self.assertEqual([r["student_no"] for r in rows], ["A-001"])
        self.assertNotIn("address", rows[0])
        self.assertIn("address", admin.get(self.students + "?details=1").json()["students"][0])

    def test_others_cannot(self):
        for url in (self.report, self.students):
            self.assertEqual(self.client.get(url).status_code, 403, url)  # the cashier


class StudentTypeTests(CashierTestCase):
    def test_new_and_transferee_become_old_the_next_school_year(self):
        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        SchoolYear.objects.create(school=self.school_b, name="2030-2031", is_current=True)  # another school's year is not used
        details = StudentDetails.objects.create(student=self.stu_a, kind="New student", enrolled_year="2026-2027")
        seen = lambda: selectors.student_type(selectors.get_student_or_404(self.school_a.pk, self.stu_a.pk))
        self.assertEqual(seen(), "New student")
        SchoolYear.objects.filter(pk=year.pk).update(name="2027-2028")
        self.assertEqual(seen(), "Old student")
        StudentDetails.objects.filter(pk=details.pk).update(kind="Transferee", enrolled_year="2028-2029")
        self.assertEqual(seen(), "Transferee")  # approved ahead for the coming year
        details.delete()
        self.assertEqual(seen(), "")


class AlphabeticalTests(CashierTestCase):
    def test_students_are_listed_by_name(self):
        for i, name in enumerate(("Zamora, Ben", "Abad, Cora")):
            Student.objects.create(school=self.school_a, student_no=f"Z-{i}", name=name)
        names = [s.name for s in selectors.students_of(self.school_a.pk)]
        self.assertEqual(names, sorted(names))


class ClosedYearTypeTests(CashierTestCase):
    def seen(self):
        student = selectors.get_student_or_404(self.school_a.pk, self.stu_a.pk)
        return selectors.student_type(student), selectors.transferred_from(student)

    def test_closing_the_year_turns_earlier_students_into_old_students(self):
        year = SchoolYear.objects.create(school=self.school_a, name="2026-2027", is_current=True)
        SchoolYear.objects.create(school=self.school_b, name="2026-2027", is_current=True, closed_at=timezone.now())
        self.assertEqual(self.seen(), ("", ""))  # another school's close changes nothing
        close = lambda at: SchoolYear.objects.filter(pk=year.pk).update(closed_at=at)
        close(timezone.now())
        self.assertEqual(self.seen(), ("Old student", ""))  # no record at all
        close(None)
        details = StudentDetails.objects.create(student=self.stu_a, kind="Transferee", previous_school="San Jose Academy",
                                                enrolled_year="2026-2027", enrolled_at=timezone.now())
        self.assertEqual(self.seen(), ("Transferee", "San Jose Academy"))
        close(timezone.now())
        self.assertEqual(self.seen(), ("Old student", "San Jose Academy"))
        StudentDetails.objects.filter(pk=details.pk).update(enrolled_at=timezone.now())  # approved after the close
        self.assertEqual(self.seen()[0], "Transferee")
        StudentDetails.objects.filter(pk=details.pk).update(enrolled_year="2027-2028", enrolled_at=details.enrolled_at)
        self.assertEqual(self.seen()[0], "Transferee")  # approved before the close, for the coming year

    def test_the_transferee_tag_survives_being_recorded_as_old(self):
        StudentDetails.objects.create(student=self.stu_a, kind="Transferee", previous_school="San Jose Academy")
        save_details(student=self.stu_a, data={"kind": "Old student"})
        self.stu_a.refresh_from_db()
        self.assertEqual(self.seen()[1], "San Jose Academy")
