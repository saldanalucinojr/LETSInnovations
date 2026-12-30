from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounting.models import Invoice, Receipt
from accounts.models import AuditEvent, User
from accounts.tests import make_user, sign_in_as
from schools.models import School
from schools.test_logo import PNG

API = "/api/v1/accounting/"


class AccountingTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.shop, self.other = (School.objects.create(name=n, product=School.Product.ACCOUNTING) for n in ("Corner Shop", "Far Shop"))
        self.mine = self.client_for(make_user("owner@shop.example", self.shop, "Accounting admin"))
        self.theirs = self.client_for(make_user("owner@far.example", self.other, "Accounting admin"))
        self.today = timezone.localdate()

    def client_for(self, user):
        client = APIClient()
        sign_in_as(client, user)
        return client

    def post(self, client, path, **data):
        return client.post(f"{API}{path}/", data, format="json")

    def invoice(self, client=None, price="100.00", quantity="2", issued=None, due=None):
        client = client or self.mine
        customer = self.post(client, "customers", name="Juan").json()
        issued = issued or self.today
        r = self.post(client, "invoices", customer_id=customer["id"], issue_date=str(issued), due_date=str(due or issued),
                      lines=[{"description": "Paint", "quantity": quantity, "unit_price": price}])
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def expense(self, client=None, **data):
        return self.post(client or self.mine, "expenses", **{"category": "Rent", "description": "January rent", "amount": "500.00",
                                                             "bill_date": str(self.today), "due_date": str(self.today), **data})

    def summary(self, client=None):
        return (client or self.mine).get(f"{API}summary/").json()


class MoneyTests(AccountingTestCase):
    def test_an_invoice_is_totalled_and_paid_in_parts_but_never_overpaid(self):
        inv = self.invoice(price="33.33", quantity="1.5")
        self.assertEqual((inv["number"], inv["total"], inv["status"]), ("INV-000001", "50.00", "Unpaid"))
        first = self.post(self.mine, "receipts", invoice_id=inv["id"], amount="20.00", method="Cash")
        self.assertEqual((first.status_code, first.json()["number"], first.json()["payer"]), (201, "R-000001", "Juan"))
        self.assertEqual(self.post(self.mine, "receipts", invoice_id=inv["id"], amount="30.01", method="Cash").status_code, 400)
        self.assertEqual(self.mine.get(f"{API}invoices/").json()[0]["status"], "Partly paid")
        self.assertEqual(self.post(self.mine, "receipts", invoice_id=inv["id"], amount="30.00", method="GCash").status_code, 201)
        paid = self.mine.get(f"{API}invoices/").json()[0]
        self.assertEqual((paid["status"], paid["balance"], len(paid["receipts"])), ("Paid", "0.00", 2))

    def test_numbers_run_per_client(self):
        self.invoice(), self.invoice()
        self.assertEqual(self.invoice(self.theirs)["number"], "INV-000001")
        self.assertEqual(self.invoice()["number"], "INV-000003")

    def test_bad_invoices_are_refused(self):
        customer = self.post(self.mine, "customers", name="Juan").json()["id"]
        line = {"description": "a", "quantity": "1", "unit_price": "1"}
        good = {"customer_id": customer, "issue_date": str(self.today), "due_date": str(self.today), "lines": [line]}
        for change in ({"lines": []}, {"due_date": str(self.today - timedelta(days=1))}, {"lines": [{**line, "unit_price": "0"}]},
                       {"lines": [{**line, "unit_price": "-5"}]}, {"lines": [{**line, "quantity": "99999999", "unit_price": "9999999999"}]}):
            self.assertEqual(self.post(self.mine, "invoices", **{**good, **change}).status_code, 400, change)

    def test_voided_money_is_not_counted_and_a_paid_invoice_cannot_be_voided(self):
        inv = self.invoice()
        paid = self.post(self.mine, "receipts", invoice_id=inv["id"], amount="200.00", method="Cash").json()
        self.assertEqual(self.post(self.mine, f"invoices/{inv['id']}/void").status_code, 400)
        self.assertEqual(self.post(self.mine, f"receipts/{paid['id']}/void", reason="typo").status_code, 200)
        self.assertEqual(self.post(self.mine, f"receipts/{paid['id']}/void", reason="again").status_code, 400)
        s = self.summary()
        self.assertEqual((s["today"], s["receivable"], s["months"][-1]["received"]), ("0.00", "200.00", "0.00"))
        self.assertEqual(self.post(self.mine, f"invoices/{inv['id']}/void").status_code, 200)
        self.assertEqual(self.summary()["receivable"], "0.00")
        self.assertEqual(self.post(self.mine, "receipts", invoice_id=inv["id"], amount="1.00", method="Cash").status_code, 400)

    def test_a_direct_sale_needs_a_payer_and_a_purpose(self):
        self.assertEqual(self.post(self.mine, "receipts", amount="10.00", method="Cash").status_code, 400)
        self.assertEqual(self.post(self.mine, "receipts", amount="10.00", method="Cash", payer="Walk-in", description="Haircut").status_code, 201)
        count = lambda d: len(self.mine.get(f"{API}receipts/?start={d}&end={d}").json())
        self.assertEqual((count(self.today), count(self.today - timedelta(days=1))), (1, 0))

    def test_an_expense_is_paid_now_or_later_but_never_overpaid(self):
        self.assertEqual(self.expense(paid_with="Bank").json()["status"], "Paid")
        later = self.expense().json()
        self.assertEqual((later["number"], later["balance"]), ("E-000002", "500.00"))
        self.assertEqual(self.post(self.mine, f"expenses/{later['id']}/payments", amount="500.01", method="Cash").status_code, 400)
        part = self.post(self.mine, f"expenses/{later['id']}/payments", amount="200.00", method="Cash").json()
        self.assertEqual((part["status"], part["balance"]), ("Partly paid", "300.00"))
        s = self.summary()
        self.assertEqual((s["payable"], s["months"][-1]["spent"], s["categories"]), ("300.00", "700.00", [{"label": "Rent", "amount": "700.00"}]))
        self.assertEqual(self.post(self.mine, f"expenses/{later['id']}/void").status_code, 400)
        self.assertEqual(self.post(self.mine, f"expense-payments/{part['payments'][0]['id']}/void").status_code, 204)
        self.assertEqual(self.post(self.mine, f"expenses/{later['id']}/void").status_code, 200)
        self.assertEqual(self.summary()["payable"], "0.00")

    def test_the_overview_counts_what_is_late_and_how_long_customers_take(self):
        issued = self.today - timedelta(days=10)
        late, settled = self.invoice(issued=issued), self.invoice(issued=issued, price="50.00")
        self.post(self.mine, "receipts", invoice_id=late["id"], amount="50.00", method="Cash")
        self.post(self.mine, "receipts", invoice_id=settled["id"], amount="100.00", method="GCash")
        s = self.summary()
        self.assertEqual(s["overdue"], {"amount": "150.00", "invoices": 1, "customers": 1})
        self.assertEqual((len(s["months"]), s["months"][-1]["days_to_pay"], s["months"][0]["days_to_pay"]), (6, 10.0, None))
        self.assertEqual(s["methods"], [{"label": "GCash", "amount": "100.00"}, {"label": "Cash", "amount": "50.00"}])

    def test_older_months_keep_their_own_totals(self):
        self.post(self.mine, "receipts", amount="10.00", method="Cash", payer="A", description="B")
        last_month = timezone.now().replace(day=1) - timedelta(days=5)
        Receipt.objects.update(created_at=last_month)
        months = self.summary()["months"]
        self.assertEqual((months[-1]["received"], months[-2]["received"]), ("0.00", "10.00"))


class AccessTests(AccountingTestCase):
    def test_one_client_never_reads_or_writes_another(self):
        inv = self.invoice(self.theirs)
        paid = self.post(self.theirs, "receipts", invoice_id=inv["id"], amount="1.00", method="Cash").json()
        supplier = self.post(self.theirs, "suppliers", name="Depot").json()
        bill = self.expense(self.theirs, supplier_id=supplier["id"], paid_with="Cash").json()
        for name in ("customers", "suppliers", "invoices", "receipts", "expenses"):
            self.assertEqual(self.mine.get(f"{API}{name}/").json(), [], name)
        for name, pk in (("customers", inv["customer"]["id"]), ("suppliers", supplier["id"])):
            self.assertEqual(self.mine.patch(f"{API}{name}/{pk}/", {"name": "X"}, format="json").status_code, 404, name)
        tries = [
            ("invoices", {"customer_id": inv["customer"]["id"], "issue_date": str(self.today), "due_date": str(self.today), "lines": [{"description": "a", "quantity": "1", "unit_price": "1"}]}),
            ("receipts", {"invoice_id": inv["id"], "amount": "1.00", "method": "Cash"}),
            (f"invoices/{inv['id']}/void", {}), (f"receipts/{paid['id']}/void", {"reason": "x"}),
            (f"expenses/{bill['id']}/payments", {"amount": "1.00", "method": "Cash"}), (f"expenses/{bill['id']}/void", {}),
            (f"expense-payments/{bill['payments'][0]['id']}/void", {}),
        ]
        for path, data in tries:
            self.assertEqual(self.post(self.mine, path, **data).status_code, 404, path)
        self.assertEqual(self.expense(supplier_id=supplier["id"]).status_code, 404)
        s = self.summary()
        self.assertEqual((s["receivable"], s["payable"], s["today"], s["overdue"]["invoices"]), ("0.00", "0.00", "0.00", 0))
        self.assertFalse(Invoice.objects.filter(school=self.shop).exists())

    def test_only_an_accounting_client_gets_in(self):
        school = School.objects.create(name="School A")
        for user in (make_user("admin@a.example", school, "School admin"),
                     make_user("crossed@a.example", school, "Accounting admin"), make_user("root", superuser=True)):
            client = self.client_for(user)
            for name in ("summary", "customers", "suppliers", "invoices", "receipts", "expenses"):
                self.assertEqual(client.get(f"{API}{name}/").status_code, 403, (user.email, name))
        self.assertEqual(APIClient().get(f"{API}summary/").status_code, 401)


class RoleTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.till = self.client_for(make_user("till@shop.example", self.shop, "Accounting cashier"))
        self.finance = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))

    def test_a_cashier_collects_and_sees_only_what_they_need(self):
        inv, paid = self.invoice(), self.invoice()
        self.post(self.mine, "receipts", invoice_id=paid["id"], amount="200.00", method="Cash")
        self.assertEqual([i["id"] for i in self.till.get(f"{API}invoices/").json()], [inv["id"]])
        r = self.post(self.till, "receipts", invoice_id=inv["id"], amount="50.00", method="Cash")
        self.assertEqual(r.status_code, 201)
        self.assertEqual([x["number"] for x in self.till.get(f"{API}receipts/").json()], [r.json()["number"]])
        self.assertEqual(len(self.mine.get(f"{API}receipts/").json()), 2)
        self.assertEqual(self.till.get(f"{API}business/").json()["name"], "Corner Shop")

    def test_a_cashier_is_kept_out_of_the_rest(self):
        inv = self.invoice()
        receipt = self.post(self.till, "receipts", invoice_id=inv["id"], amount="50.00", method="Cash").json()
        for name in ("summary", "suppliers", "expenses", "staff", "activity"):
            self.assertEqual(self.till.get(f"{API}{name}/").status_code, 403, name)
        self.assertEqual(self.till.patch(f"{API}customers/{inv['customer']['id']}/", {"name": "X"}, format="json").status_code, 403)
        for path in ("invoices", "expenses", "staff", f"invoices/{inv['id']}/void", f"receipts/{receipt['id']}/void"):
            self.assertEqual(self.post(self.till, path).status_code, 403, path)

    def test_a_finance_officer_does_all_but_the_staff(self):
        for name in ("summary", "customers", "suppliers", "invoices", "receipts", "expenses", "business"):
            self.assertEqual(self.finance.get(f"{API}{name}/").status_code, 200, name)
        inv = self.invoice(self.finance)
        self.assertEqual(self.post(self.finance, f"invoices/{inv['id']}/void").status_code, 200)
        self.assertIn("by ", AuditEvent.objects.filter(school=self.shop).first().text)
        pk = User.objects.get(email="till@shop.example").pk
        self.assertEqual(self.finance.get(f"{API}activity/").status_code, 403)
        self.assertEqual((self.finance.get(f"{API}staff/").status_code, self.post(self.finance, "staff").status_code), (403, 403))
        self.assertEqual(self.finance.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").status_code, 403)
        self.assertEqual(self.post(self.finance, f"staff/{pk}/password").status_code, 403)


class CustomerTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.till = self.client_for(make_user("till@shop.example", self.shop, "Accounting cashier"))

    def test_a_cashier_adds_a_customer_or_a_student_and_finds_them(self):
        juan = self.post(self.till, "customers", name="Juan", phone="0917")
        ana = self.post(self.till, "customers", name="Ana", kind="Student", grade="Grade 1", code="123456789012")
        self.assertEqual((juan.status_code, juan.json()["code"], ana.status_code), (201, "C-000001", 201))
        self.assertEqual(self.till.get(f"{API}customers/").json()[1], {"id": juan.json()["id"], "name": "Juan", "kind": "Customer", "code": "C-000001", "grade": "", "section": "", "total_paid": "0.00"})
        self.assertIn("phone", self.mine.get(f"{API}customers/").json()[0])

    def test_an_id_is_used_once_per_business_and_an_lrn_has_12_digits(self):
        self.assertEqual(self.post(self.mine, "customers", name="Juan", code="vip-1").status_code, 201)
        again = self.post(self.mine, "customers", name="Ana", code="VIP-1")
        self.assertEqual((again.status_code, again.json()["detail"]), (400, "VIP-1 already belongs to Juan."))
        self.assertEqual(self.post(self.theirs, "customers", name="Ana", code="VIP-1").status_code, 201)
        for code in ("", "123", "12345678901a"):
            self.assertEqual(self.post(self.mine, "customers", name="Ana", kind="Student", grade="Grade 1", code=code).status_code, 400, code)

    def test_the_next_free_id_skips_one_typed_by_hand_and_an_edit_keeps_it(self):
        self.post(self.mine, "customers", name="Juan", code="C-000002")
        ana = self.post(self.mine, "customers", name="Ana").json()
        self.assertEqual(ana["code"], "C-000003")
        edit = lambda **data: self.mine.patch(f"{API}customers/{ana['id']}/", data, format="json")
        self.assertEqual(edit(name="Ana Cruz").json()["code"], "C-000003")
        self.assertEqual((edit(code="C-000002").status_code, edit(kind="Student").status_code), (400, 400))
        self.assertEqual(edit(kind="Student", grade="Grade 1", code="123456789012").json()["code"], "123456789012")

    def test_a_receipt_of_several_items_is_totalled(self):
        ana = self.post(self.till, "customers", name="Ana", kind="Student", grade="Grade 1", code="123456789012").json()
        lines = [{"description": "Tuition", "amount": "1500.50"}, {"description": "Books", "amount": "99.50"}]
        r = self.post(self.till, "receipts", customer_id=ana["id"], method="GCash", lines=lines, amount="1.00")
        self.assertEqual(r.status_code, 201, r.content)
        r = r.json()
        self.assertEqual((r["amount"], r["payer"], r["description"], r["lines"], r["customer"]["code"]), ("1600.00", "Ana", "Tuition, Books", lines, "123456789012"))
        inv = self.invoice()
        for bad in ({"customer_id": ana["id"]}, {"invoice_id": inv["id"], "lines": lines}, {"payer": "A", "lines": lines * 11},
                    {"payer": "A", "lines": [{"description": "a", "amount": "0"}]}, {"lines": lines}):
            self.assertEqual(self.post(self.till, "receipts", method="Cash", **bad).status_code, 400, bad)

    def test_the_cashiers_totals_count_only_their_own_live_receipts(self):
        ana = self.post(self.till, "customers", name="Ana", kind="Student", grade="Grade 1", code="123456789012").json()
        sale = {"customer_id": ana["id"], "description": "Books"}
        self.post(self.till, "receipts", method="Cash", amount="100.00", **sale)
        self.post(self.till, "receipts", method="GCash", amount="50.00", invoice_id=self.invoice()["id"])
        wrong = self.post(self.till, "receipts", method="Cash", amount="7.00", **sale).json()
        self.post(self.mine, f"receipts/{wrong['id']}/void", reason="typo")
        self.post(self.mine, "receipts", method="Cash", amount="30.00", **sale)  # the owner's own
        self.post(self.theirs, "receipts", method="Cash", amount="999.00", payer="Far", description="a")
        r = self.till.get(f"{API}report/?start={self.today}&end={self.today}").json()
        self.assertEqual((r["total"], r["count"], r["voided"], len(r["receipts"])), ("150.00", 2, 1, 3))
        self.assertEqual([(m["label"], m["amount"]) for m in r["methods"]], [("Cash", "100.00"), ("GCash", "50.00")])
        self.assertEqual([(k["label"], k["amount"]) for k in r["kinds"]], [("Invoice payments", "50.00"), ("Direct payments", "100.00")])
        d = self.till.get(f"{API}desk/").json()
        self.assertEqual((d["today"]["total"], d["month"]["count"], d["months"][-1]["received"], d["customers"], d["students"]), ("150.00", 2, "150.00", 1, 1))
        paid = {c["name"]: c["total_paid"] for c in self.till.get(f"{API}customers/").json()}
        self.assertEqual(paid, {"Ana": "130.00", "Juan": "50.00"})
        for bad in ("", f"?start={self.today}", f"?start={self.today}&end={self.today - timedelta(days=1)}"):
            self.assertEqual(self.till.get(f"{API}report/{bad}").status_code, 400, bad)
        outsider = self.client_for(make_user("reg@a.example", School.objects.create(name="School A"), "Cashier"))
        for name in ("desk", "report"):
            self.assertEqual((outsider.get(f"{API}{name}/").status_code, APIClient().get(f"{API}{name}/").status_code), (403, 401), name)

    def test_another_business_is_out_of_reach(self):
        far = self.post(self.theirs, "customers", name="Far").json()
        self.assertEqual(self.till.get(f"{API}customers/").json(), [])
        self.assertEqual(self.post(self.till, "receipts", customer_id=far["id"], description="a", amount="1.00", method="Cash").status_code, 404)
        self.assertFalse(Receipt.objects.exists())


class StudentTests(AccountingTestCase):
    LRN = "123456789012"

    def setUp(self):
        super().setUp()
        self.till = self.client_for(make_user("till@shop.example", self.shop, "Accounting cashier"))

    def student(self, client=None, **data):
        return self.post(client or self.mine, "customers", **{"name": "Cruz, Ana", "kind": "Student", "grade": "K-1", **data})

    def row(self, last="Cruz", first="Ana", **data):
        return {"last_name": last, "first_name": first, "grade": "Grade 1", "lrn": self.LRN, **data}

    def upload(self, *rows, client=None):
        return self.post(client or self.mine, "customers/import", students=rows)

    def on_file(self, client=None):
        return {c["name"]: c for c in (client or self.mine).get(f"{API}customers/").json()}

    def test_only_kindergarten_may_lack_an_lrn_and_only_until_grade_1(self):
        for bad in ({"grade": ""}, {"grade": "Grade 1"}, {"grade": "Grade 13"}, {"code": "ABC"}, {"code": "C-000009"}):
            self.assertEqual(self.student(**bad).status_code, 400, bad)
        ana = self.student(section="Rose", guardian_name="Rosa").json()
        self.assertEqual((ana["code"], ana["section"], ana["guardian_name"]), ("C-000001", "Rose", "Rosa"))
        edit = lambda **data: self.mine.patch(f"{API}customers/{ana['id']}/", data, format="json")
        self.assertEqual(edit(grade="K-2", code="").json()["code"], "C-000001")
        self.assertEqual((edit(grade="Grade 1").status_code, edit(grade="Grade 1", code="").status_code), (400, 400))
        self.assertEqual(edit(grade="Grade 1", code=self.LRN).json()["code"], self.LRN)
        other = edit(kind="Customer", code="").json()
        self.assertEqual((other["code"], other["grade"], other["section"], other["guardian_name"]), ("C-000001", "", "", ""))

    def test_a_cashier_sees_the_grade_but_never_the_guardian(self):
        ana = self.student(guardian_name="Rosa", phone="0917", section="Rose").json()
        self.post(self.mine, "invoices", customer_id=ana["id"], issue_date=str(self.today), due_date=str(self.today),
                  lines=[{"description": "Tuition", "quantity": "1", "unit_price": "5"}])
        for name in ("customers", "invoices"):
            answer = self.till.get(f"{API}{name}/").content.decode()
            self.assertIn("Rose", answer)
            for private in ("Rosa", "0917", "guardian"):
                self.assertNotIn(private, answer, name)

    def test_a_list_adds_new_students_and_updates_the_ones_on_file(self):
        self.student(name="Lim, Ben", guardian_name="Joy", phone="0917")  # no LRN yet
        r = self.upload(self.row(section="Rose"), self.row("lim", "ben", lrn="222222222222", section="Lily"), self.row("Tan", "Cy", lrn="", grade="K-2"))
        self.assertEqual((r.status_code, r.json()), (200, {"added": 2, "updated": 1}), r.content)
        people = self.on_file()
        self.assertEqual({n: (p["code"], p["grade"], p["section"]) for n, p in people.items()},
                         {"Cruz, Ana": (self.LRN, "Grade 1", "Rose"), "lim, ben": ("222222222222", "Grade 1", "Lily"), "Tan, Cy": ("C-000002", "K-2", "")})
        self.assertEqual((people["lim, ben"]["guardian_name"], people["lim, ben"]["phone"]), ("Joy", "0917"))
        again = self.upload(self.row(last="Cruz-Uy", grade="Grade 2"), self.row("Tan", "Cy", lrn="", grade="K-2"))
        self.assertEqual(again.json(), {"added": 0, "updated": 2})
        self.assertEqual((self.on_file()["Cruz-Uy, Ana"]["grade"], len(self.on_file())), ("Grade 2", 3))
        self.assertIn("uploaded a student list: 0 added, 2 updated", AuditEvent.objects.filter(school=self.shop).first().text)

    def test_one_wrong_line_saves_nothing_and_every_problem_is_named(self):
        self.post(self.mine, "customers", name="Canteen", code="333333333333")
        self.student(name="Uy, Al", code="444444444444")
        r = self.upload(self.row(), self.row("Lim", "Ben"), self.row("Lee", "Bo", lrn=""), self.row("Go", "Di", lrn="333333333333"),
                        self.row("Uy", "Al", lrn="", grade="K-2"), self.row("Ong", "Ed", lrn="555555555555"))
        self.assertEqual((r.status_code, [p["row"] for p in r.json()["problems"]]), (400, [1, 2, 3, 4]), r.content)
        r = self.upload(self.row(), self.row(lrn="123"), self.row(first=""), self.row(grade="Grade 13"))
        self.assertEqual((r.status_code, [p["row"] for p in r.json()["problems"]]), (400, [1, 2, 3]))
        self.assertIn("First name", r.json()["problems"][1]["text"])
        self.assertEqual(set(self.on_file()), {"Canteen", "Uy, Al"})
        self.student(name="Sy, Mo"), self.student(name="Sy, Mo")
        self.assertIn("named Sy, Mo", self.upload(self.row("Sy", "Mo")).json()["problems"][0]["text"])

    def test_the_size_of_a_list(self):
        many = [self.row("Cruz", f"Ana {n}", lrn=f"{n:012d}") for n in range(2001)]
        self.assertEqual((self.upload().status_code, self.upload(*many).status_code), (400, 400))
        self.assertEqual(self.upload(*many[:2000]).json(), {"added": 2000, "updated": 0})
        with self.assertNumQueries(self.queries_of(lambda: self.upload(self.row(lrn="999999999999")))):  # not one query per student
            self.upload(self.row(lrn="999999999999"), self.row("Lim", lrn="888888888888"), self.row("Tan", lrn=f"{5:012d}"))

    def queries_of(self, action):
        with CaptureQueriesContext(connection) as seen:
            action()
        return len(seen) + 1  # the update of those on file

    def test_a_list_stays_in_its_school_and_a_cashier_cannot_upload(self):
        self.assertEqual(self.upload(self.row(), client=self.till).status_code, 403)
        self.student(self.theirs, name="Cruz, Ana")
        self.student(self.theirs, name="Far, Kid", grade="Grade 1", code=self.LRN)
        before = self.on_file(self.theirs)
        self.assertEqual(self.upload(self.row()).json(), {"added": 1, "updated": 0})
        self.assertEqual(self.on_file(self.theirs), before)


class ReportTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.users = {n: make_user(f"{n}@shop.example", self.shop, "Accounting cashier") for n in ("ana", "ben")}
        self.till, self.new = self.client_for(self.users["ana"]), self.client_for(self.users["ben"])
        for client, amount in ((self.mine, "10.00"), (self.till, "20.00"), (self.till, "5.00"), (self.theirs, "999.00")):
            self.post(client, "receipts", payer="A", description="b", method="Cash", amount=amount)

    def report(self, client, **asked):
        return client.get(f"{API}report/", {"start": self.today, "end": self.today, **asked})

    def test_the_office_sees_everyone_or_one_person(self):
        for client in (self.mine, self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))):
            r = self.report(client).json()
            self.assertEqual((r["total"], r["count"], sorted((p["amount"], p["count"]) for p in r["people"])), ("35.00", 3, [("10.00", 1), ("25.00", 2)]))
            r = self.report(client, received_by=self.users["ana"].pk).json()
            self.assertEqual((r["total"], len(r["receipts"]), len(r["people"])), ("25.00", 2, 2))
        far = User.objects.get(email="owner@far.example").pk
        self.assertEqual((self.report(self.mine, received_by=far).status_code, self.report(self.mine, received_by="x").status_code), (404, 400))

    def test_a_cashier_gets_only_their_own_whoever_they_ask_for(self):
        owner = User.objects.get(email="owner@shop.example").pk
        for asked in ({}, {"received_by": owner}):
            r = self.report(self.till, **asked).json()
            self.assertEqual((r["total"], r["people"]), ("25.00", []))
        self.assertEqual(self.report(self.new).json()["total"], "0.00")  # nothing collected yet


class SchoolDetailsTests(AccountingTestCase):
    good = {"tin": "123-456-789-000", "phone": "(02) 8123 4567", "email": "Office@Shop.example", "address": "1 Rizal St", "barangay": "Poblacion", "city": "Makati", "province": "Metro Manila"}

    def setUp(self):
        super().setUp()
        self.staff = [self.client_for(make_user(f"{r[:3].lower()}@shop.example", self.shop, r)) for r in ("Accounting cashier", "Finance officer")]

    def patch(self, client, **data):
        return client.patch(f"{API}business/", data, format="json")

    def logo(self, client, data=PNG):
        return client.post(f"{API}logo/", {"file": SimpleUploadedFile("logo.png", data)}, format="multipart")

    def test_the_admin_changes_the_details_but_not_the_name(self):
        r = self.patch(self.mine, **self.good, name="New name", plan="Standard")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["name"], r.json()["address"], r.json()["street"]), ("Corner Shop", "1 Rizal St, Poblacion, Makati, Metro Manila", "1 Rizal St"))
        self.shop.refresh_from_db(), self.other.refresh_from_db()
        self.assertEqual((self.shop.email, self.shop.plan, self.other.tin), ("office@shop.example", "Trial", ""))
        self.assertIn("changed the school details", AuditEvent.objects.filter(school=self.shop).first().text)
        for bad in ({"tin": "12"}, {"phone": "123"}, {"email": "x"}, {"address": ""}):
            self.assertEqual(self.patch(self.mine, **bad).status_code, 400, bad)
        for client in self.staff:
            self.assertEqual((self.patch(client, **self.good).status_code, client.get(f"{API}business/").json()["tin"]), (403, "123-456-789-000"))

    def test_the_logo_is_seen_by_the_school_and_set_by_its_admin(self):
        self.assertEqual(self.mine.get(f"{API}logo/").status_code, 204)
        self.assertEqual((self.logo(self.mine).status_code, self.logo(self.mine, b"<svg/>").status_code, self.logo(self.mine, PNG + b"0" * 1024 * 1024).status_code), (204, 400, 400))
        for client in self.staff:
            self.assertEqual((self.logo(client).status_code, client.get(f"{API}logo/").content), (403, PNG))
        self.assertEqual((self.theirs.get(f"{API}logo/").status_code, APIClient().get(f"{API}logo/").status_code), (204, 401))


class StaffTests(AccountingTestCase):
    new = {"first_name": "Ana", "last_name": "Cruz", "email": "ana.cruz", "role": "Accounting cashier"}

    def test_the_owner_adds_edits_suspends_and_resets(self):
        r = self.post(self.mine, "staff", **self.new)
        self.assertEqual((r.status_code, r.json()["name"], r.json()["status"]), (201, "Cruz, Ana", "Invited"))
        pk, client = r.json()["id"], APIClient()
        log_in = lambda pw: client.post("/api/v1/auth/login/", {"email": "ana.cruz", "password": pw}, format="json").status_code
        self.assertEqual(log_in(r.json()["temporary_password"]), 200)
        self.assertEqual(client.get(f"{API}receipts/").status_code, 403)  # not before they choose their own password
        self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"role": "Finance officer"}, format="json").json()["role"], "Finance officer")
        again = self.post(self.mine, f"staff/{pk}/password").json()["temporary_password"]
        self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").json()["status"], "Suspended")
        self.assertEqual(log_in(again), 401)
        self.assertTrue(self.mine.get(f"{API}activity/").json())

    def test_staff_never_get_a_role_outside_the_two(self):
        for change in ({"role": "Accounting admin"}, {"role": "School admin"}, {"role": "Cashier"}, {"first_name": ""}, {"email": "owner@far.example"}):
            self.assertEqual(self.post(self.mine, "staff", **{**self.new, **change}).status_code, 400, change)

    def test_the_owner_reaches_neither_themselves_nor_another_business(self):
        theirs = self.post(self.theirs, "staff", **self.new).json()["id"]
        self.assertEqual(self.mine.get(f"{API}staff/").json(), [])
        for pk in (theirs, User.objects.get(email="owner@shop.example").pk):
            self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").status_code, 404)
            self.assertEqual(self.post(self.mine, f"staff/{pk}/password").status_code, 404)
        self.assertNotIn("Ana", str(self.mine.get(f"{API}activity/").json()))
