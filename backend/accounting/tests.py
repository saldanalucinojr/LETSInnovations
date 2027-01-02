from datetime import timedelta
from importlib import import_module
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from accounting.models import Customer, Invoice, Receipt, Supply
from accounts import roles, selectors as account_selectors, services as account_services
from accounts.models import AuditEvent, User
from accounts.tests import make_user, sign_in_as
from schools import services as school_services
from schools.models import School
from schools.test_logo import PNG

API = "/api/v1/accounting/"


class AccountingTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.shop, self.other = (School.objects.create(name=n, product=School.Product.ACCOUNTING, plan=School.Plan.STANDARD) for n in ("Corner Shop", "Far Shop"))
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
        customer = self.post(client, "customers", name="Juan", anyway=True).json()
        issued = issued or self.today
        r = self.post(client, "invoices", customer_id=customer["id"], issue_date=str(issued), due_date=str(due or issued),
                      lines=[{"description": "Paint", "quantity": quantity, "unit_price": price}])
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def expense(self, client=None, **data):
        return self.post(client or self.mine, "expenses", **{"anyway": True, "category": "Rent", "description": "January rent", "amount": "500.00",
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


class DuplicateWarningTests(AccountingTestCase):
    def twice(self, path, again=None, **data):
        """The first is saved, the second warned about, and saved all the same when the user says so."""
        self.assertEqual(self.post(self.theirs, path, **data).status_code, 201)  # another school never causes a warning
        self.assertEqual(self.post(self.mine, path, **data).status_code, 201)
        warned = self.post(self.mine, path, **{**data, **(again or {})})
        self.assertEqual(warned.status_code, 409, warned.content)
        self.assertEqual(len(self.mine.get(f"{API}{path}/").json()), 1)
        self.assertEqual(self.post(self.mine, path, **data, anyway=True).status_code, 201)
        return warned.json()["detail"]

    def test_the_same_payer_or_supplier(self):
        self.assertIn("C-000001", self.twice("customers", {"name": "  juan  CRUZ"}, name="Juan Cruz"))
        self.assertIn("A supplier named Depot", self.twice("suppliers", {"name": "DEPOT"}, name="Depot"))

    def test_the_same_bill(self):
        bill = {"category": "Rent", "description": "January rent", "amount": "500.00", "bill_date": "2026-01-05", "due_date": "2026-01-31"}
        self.assertIn("E-000001, January rent, 500.00, dated Jan 5, 2026", self.twice("expenses", **bill))
        send = lambda **changes: self.post(self.mine, "expenses", **{**bill, **changes}).status_code
        self.assertEqual([send(amount="501"), send(bill_date="2026-01-06"), send(description="Other")], [201, 201, 201])
        depot = self.post(self.mine, "suppliers", name="Depot").json()["id"]
        self.assertEqual(send(supplier_id=depot, reference="A-1"), 201)
        self.assertEqual(send(supplier_id=depot, reference="a-1", amount="9", bill_date="2026-01-09"), 409)  # same bill number
        self.assertEqual(send(supplier_id=depot, description="Typed in another way"), 409)
        self.assertEqual(send(supplier_id=depot, reference="A-2"), 201)  # another bill number is another bill

    def test_a_void_bill_can_be_entered_again(self):
        bill = {"category": "Rent", "description": "Rent", "amount": "5", "bill_date": "2026-01-05", "due_date": "2026-01-31"}
        first = self.post(self.mine, "expenses", **bill).json()
        self.assertEqual(self.post(self.mine, f"expenses/{first['id']}/void").status_code, 200)
        self.assertEqual(self.post(self.mine, "expenses", **bill).status_code, 201)


class RoleTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        make_user("till@shop.example", self.shop, "Finance officer")
        self.finance = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))

    def test_a_finance_officer_takes_payments_and_finds_what_is_still_owed(self):
        first, paid = self.invoice(), self.invoice()
        self.assertEqual(self.post(self.finance, "receipts", invoice_id=paid["id"], amount=paid["balance"], method="Cash").status_code, 201)
        self.assertEqual(self.post(self.finance, "receipts", invoice_id=first["id"], amount="50.00", method="Cash").status_code, 201)
        self.assertEqual([i["id"] for i in self.finance.get(f"{API}invoices/?owed=1").json()], [first["id"]])
        self.assertEqual(len(self.finance.get(f"{API}invoices/").json()), 2)

    def test_every_accounting_cashier_becomes_a_finance_officer(self):
        old, _ = Group.objects.get_or_create(name="Accounting cashier")
        user = make_user("old@shop.example", self.shop, "Finance officer")
        user.groups.set([old])
        import_module("accounts.migrations.0020_merge_accounting_cashier").merge(apps, None)
        self.assertEqual([g.name for g in user.groups.all()], ["Finance officer"])
        self.assertFalse(Group.objects.filter(name="Accounting cashier").exists())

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
        self.till = self.client_for(make_user("till@shop.example", self.shop, "Finance officer"))

    def test_a_finance_officer_adds_a_customer_or_a_student_and_finds_them(self):
        juan = self.post(self.till, "customers", name="Juan", phone="0917")
        ana = self.post(self.till, "customers", name="Ana", kind="Student", grade="Grade 1", code="123456789012")
        self.assertEqual((juan.status_code, juan.json()["code"], ana.status_code), (201, "C-000001", 201))
        found = self.till.get(f"{API}customers/").json()[1]
        self.assertEqual((found["id"], found["code"], found["phone"], found["total_paid"], found["owes"]), (juan.json()["id"], "C-000001", "0917", "0.00", "0.00"))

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

    def test_the_totals_count_only_live_receipts(self):
        ana = self.post(self.till, "customers", name="Ana", kind="Student", grade="Grade 1", code="123456789012").json()
        sale = {"customer_id": ana["id"], "description": "Books"}
        self.post(self.till, "receipts", method="Cash", amount="100.00", **sale)
        self.post(self.till, "receipts", method="GCash", amount="50.00", invoice_id=self.invoice()["id"])
        wrong = self.post(self.till, "receipts", method="Cash", amount="7.00", **sale).json()
        self.post(self.mine, f"receipts/{wrong['id']}/void", reason="typo")
        self.post(self.mine, "receipts", method="Cash", amount="30.00", **sale)
        self.post(self.theirs, "receipts", method="Cash", amount="999.00", payer="Far", description="a")
        r = self.till.get(f"{API}report/?start={self.today}&end={self.today}&received_by={User.objects.get(email='till@shop.example').pk}").json()
        self.assertEqual((r["total"], r["count"], r["voided"], len(r["receipts"])), ("150.00", 2, 1, 3))
        self.assertEqual([(m["label"], m["amount"]) for m in r["methods"]], [("Cash", "100.00"), ("GCash", "50.00")])
        self.assertEqual([(k["label"], k["amount"]) for k in r["kinds"]], [("Invoice payments", "50.00"), ("Direct payments", "100.00")])
        people = {c["name"]: (c["total_paid"], c["owes"]) for c in self.till.get(f"{API}customers/").json()}
        self.assertEqual(people, {"Ana": ("130.00", "0.00"), "Juan": ("50.00", "150.00")})
        for bad in ("", f"?start={self.today}", f"?start={self.today}&end={self.today - timedelta(days=1)}"):
            self.assertEqual(self.till.get(f"{API}report/{bad}").status_code, 400, bad)
        outsider = self.client_for(make_user("reg@a.example", School.objects.create(name="School A"), "Cashier"))
        self.assertEqual((outsider.get(f"{API}report/").status_code, APIClient().get(f"{API}report/").status_code), (403, 401))

    def test_another_business_is_out_of_reach(self):
        far = self.post(self.theirs, "customers", name="Far").json()
        self.assertEqual(self.till.get(f"{API}customers/").json(), [])
        self.assertEqual(self.post(self.till, "receipts", customer_id=far["id"], description="a", amount="1.00", method="Cash").status_code, 404)
        self.assertFalse(Receipt.objects.exists())


class StudentTests(AccountingTestCase):
    LRN = "123456789012"

    def setUp(self):
        super().setUp()
        self.till = self.client_for(make_user("till@shop.example", self.shop, "Finance officer"))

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
        self.student(name="Sy, Mo"), self.student(name="Sy, Mo", anyway=True)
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

    def test_a_list_stays_in_its_school(self):
        self.student(self.theirs, name="Cruz, Ana")
        self.student(self.theirs, name="Far, Kid", grade="Grade 1", code=self.LRN)
        before = self.on_file(self.theirs)
        self.assertEqual(self.upload(self.row(), client=self.till).json(), {"added": 1, "updated": 0})
        self.assertEqual(self.on_file(self.theirs), before)


class ReportTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.users = {n: make_user(f"{n}@shop.example", self.shop, "Finance officer") for n in ("ana", "ben")}
        self.till = self.client_for(self.users["ana"])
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


    def test_expenses_paid_in_the_period_are_reported(self):
        bill = {"category": "Rent", "description": "January rent", "bill_date": "2026-01-05", "due_date": "2026-01-31"}
        self.post(self.mine, "expenses", **bill, amount="50.00", paid_with="Cash")
        self.post(self.mine, "expenses", **bill, amount="8.00")  # not paid: no money went out
        self.post(self.theirs, "expenses", **bill, amount="999.00", paid_with="Cash")
        r = self.report(self.mine).json()
        self.assertEqual((r["total"], r["spent"], r["net"], r["spent_count"], len(r["expenses"])), ("35.00", "50.00", "-15.00", 1, 1))
        self.assertEqual((r["expenses"][0]["number"], r["expenses"][0]["description"], [c["label"] for c in r["categories"]]), ("E-000001", "January rent", ["Rent"]))
        owner = User.objects.get(email="owner@shop.example").pk
        self.assertIn(owner, [p["id"] for p in r["people"]])
        self.assertEqual(self.report(self.mine, received_by=self.users["ana"].pk).json()["spent"], "0.00")
        self.assertEqual(self.report(self.mine, status="Void").json()["expenses"], [])

    def test_a_student_added_with_name_parts_and_a_typed_log_in(self):
        student = {"kind": "Student", "grade": "Grade 1", "code": "123456789012", "last_name": "Santos", "first_name": "Ana", "middle_name": "Cruz"}
        half = self.post(self.mine, "customers", **student, username="ana.santos")
        self.assertEqual(half.status_code, 400)
        r = self.post(self.mine, "customers", **student, username="ana.santos", password="correct-horse-battery-9")
        self.assertEqual((r.status_code, r.json()["name"], r.json()["last_name"], "password" in r.json()), (201, "Santos, Ana Cruz", "Santos", False))
        user = User.objects.get(email="ana.santos")
        self.assertEqual((user.role, user.school_id, user.payer.pk), ("Payer", self.shop.pk, r.json()["id"]))
        taken = self.post(self.mine, "customers", **{**student, "code": "123456789013", "first_name": "Bea"}, username="ana.santos", password="correct-horse-battery-9")
        self.assertEqual(taken.status_code, 400)
        renamed = self.mine.patch(f"{API}customers/{r.json()['id']}/", {"name": "Canteen"}, format="json")
        self.assertEqual((renamed.json()["name"], renamed.json()["last_name"]), ("Canteen", ""))

    def test_the_report_can_keep_one_status(self):
        wrong = self.post(self.till, "receipts", payer="A", description="b", method="Cash", amount="7.00").json()
        self.post(self.mine, f"receipts/{wrong['id']}/void", reason="typo")
        for asked, expected in (({}, ("35.00", 3, 1, 4)), ({"status": "Posted"}, ("35.00", 3, 0, 3)), ({"status": "Void"}, ("0.00", 0, 1, 1)),
                                ({"status": "Void", "received_by": self.users["ben"].pk}, None), ({"status": "Void", "received_by": self.users["ana"].pk}, ("0.00", 0, 1, 1))):
            response = self.report(self.mine, **asked)
            if expected is None:
                self.assertEqual(response.status_code, 404)  # Ben collected nothing
                continue
            r = response.json()
            self.assertEqual((r["total"], r["count"], r["voided"], len(r["receipts"])), expected, asked)
        self.assertEqual(self.report(self.mine, status="x").status_code, 400)


class RegistrationTests(AccountingTestCase):
    LRN = "123456789012"

    def setUp(self):
        super().setUp()
        self.officer = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))
        School.objects.filter(pk__in=(self.shop.pk, self.other.pk)).update(registration_open=True)

    def send(self, school=None, **data):
        return self.post(APIClient(), f"register/{(school or self.shop).slug}", **{
            "last_name": "Cruz", "first_name": "Ana", "grade": "Grade 1", "lrn": self.LRN, "guardian_name": "Rosa Cruz", "phone": "0917 123 4567",
            "username": "ana.cruz", "password": "chosen-by-ana-1", "consent": True, **data})

    def waiting(self, client=None):
        return (client or self.officer).get(f"{API}registrations/").json()

    def approve(self, registration, client=None, **changes):
        data = {k: registration[k] for k in ("name", "code", "grade", "section", "guardian_name", "phone", "email", "address")}
        return self.post(client or self.officer, f"registrations/{registration['id']}/approve", **{**data, **changes})

    def on_file(self, client=None):
        return (client or self.officer).get(f"{API}customers/").json()

    def test_a_registration_waits_until_the_office_adds_it(self):
        sent = self.send()
        self.assertEqual(sent.status_code, 201, sent.content)
        self.assertEqual(self.on_file(), [])
        [w] = self.waiting()
        self.assertEqual((w["number"], w["name"], w["on_file"]), (sent.json()["number"], "Cruz, Ana", None))
        self.assertEqual(self.approve(w, section="Rizal").status_code, 201)
        [s] = self.on_file()
        self.assertEqual((s["kind"], s["code"], s["section"], s["guardian_name"]), ("Student", self.LRN, "Rizal", "Rosa Cruz"))
        self.assertEqual(self.waiting(), [])
        self.assertEqual(Customer.objects.get(pk=s["id"]).consent_name, "")
        self.assertEqual(self.approve(w).status_code, 400)  # already done

    def log_in(self, name="ana.cruz", password="chosen-by-ana-1"):
        return APIClient().post("/api/v1/auth/login/", {"email": name, "password": password}, format="json")

    def test_they_log_in_with_what_they_typed_on_the_form(self):
        self.send()
        [w] = self.waiting()
        self.assertEqual((w["username"], w["has_password"], "password" in w), ("ana.cruz", True, False))
        self.assertEqual(self.log_in().status_code, 401)  # not before the office adds them
        self.assertEqual(self.send(self.other, lrn="2" * 12).status_code, 400)  # the username is held, at every school
        self.assertEqual(self.approve(w, username="owner@far.example").status_code, 400)
        self.assertEqual(self.approve(w).status_code, 201)
        self.assertEqual(self.log_in().json()["role"], "Payer")

    def test_the_office_may_correct_the_username_and_type_another_password(self):
        self.send()
        self.assertEqual(self.approve(self.waiting()[0], username="ana", password="typed-by-office-1").status_code, 201)
        self.assertEqual((self.log_in().status_code, self.log_in("ana", "typed-by-office-1").status_code), (401, 200))

    def test_a_student_who_has_a_log_in_keeps_it(self):
        [ana] = [self.post(self.mine, "customers", name="Cruz, Ana", kind="Student", grade="K-2", code=self.LRN, username="ana.first", password="typed-by-office-1").json()]
        self.send()
        self.assertEqual(self.approve(self.waiting()[0], update=True).status_code, 201)
        self.assertEqual((User.objects.get(payer=ana["id"]).email, self.log_in("ana.first", "typed-by-office-1").status_code, self.log_in().status_code), ("ana.first", 200, 401))

    def test_a_student_on_file_is_changed_only_when_the_office_says_so(self):
        self.post(self.mine, "customers", name="Cruz, Ana M.", kind="Student", grade="K-2", code=self.LRN, section="Rosas", email="ana@home.example")
        self.assertEqual(self.send().status_code, 201)  # the public form does not tell that the LRN is taken
        [w] = self.waiting()
        self.assertEqual(w["on_file"]["name"], "Cruz, Ana M.")
        self.assertEqual(self.approve(w).status_code, 400)
        self.assertEqual(self.approve(w, update=True).status_code, 201)
        [s] = self.on_file()
        self.assertEqual((s["name"], s["grade"], s["section"], s["email"]), ("Cruz, Ana", "Grade 1", "Rosas", "ana@home.example"))

    def test_the_form_refuses_what_is_missing_or_wrong(self):
        for change in ({"lrn": ""}, {"lrn": "123"}, {"consent": False}, {"guardian_name": ""}, {"phone": "call me"}, {"grade": "Grade 99"}, {"last_name": ""}, {"username": ""}, {"password": ""}, {"password": "1234567"}, {"password": "ana.cruz"}):
            self.assertEqual(self.send(**change).status_code, 400, change)
        self.assertEqual(self.send(website="http://spam.example").status_code, 201)  # a bot is not told
        self.assertEqual(self.waiting(), [])
        self.assertEqual(self.send(grade="K-1", lrn="", phone="").status_code, 201)  # the phone is optional
        self.assertEqual(self.approve(self.waiting()[0]).json()["code"], "C-000001")

    def test_the_form_is_always_open_until_the_account_stops(self):
        link = f"{API}registrations/link/"
        School.objects.filter(pk=self.shop.pk).update(registration_open=False)  # the old switch no longer counts here
        self.assertEqual(self.officer.get(link).json(), {"school": "Corner Shop", "slug": self.shop.slug, "open": True})
        self.assertEqual(self.mine.patch(link, {"open": False}, format="json").status_code, 405)
        self.assertEqual(self.send().status_code, 201)
        School.objects.filter(pk=self.shop.pk).update(status=School.Status.SUSPENDED)
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(APIClient().get(f"{API}register/{self.shop.slug}/").json(), {"school": "Corner Shop", "open": False})

    def test_registrations_stay_in_their_school(self):
        self.send()
        [w] = self.waiting()
        self.assertEqual(self.waiting(self.theirs), [])
        self.assertEqual(self.approve(w, self.theirs).status_code, 400)
        self.assertEqual(self.post(self.theirs, f"registrations/{w['id']}/remove").status_code, 400)
        self.assertEqual((len(self.waiting()), self.on_file(self.theirs)), (1, []))
        self.assertEqual(APIClient().get(f"{API}registrations/").status_code, 401)
        self.assertEqual(self.post(self.officer, f"registrations/{w['id']}/remove").status_code, 204)
        self.assertEqual((self.waiting(), self.on_file()), ([], []))

    def test_a_link_of_the_other_product_does_not_work(self):
        sis = School.objects.create(name="Corner School", registration_open=True)
        self.assertEqual((self.send(sis).status_code, APIClient().get(f"/api/v1/enroll/{self.shop.slug}/").status_code), (404, 404))


class SchoolDetailsTests(AccountingTestCase):
    good = {"tin": "123-456-789-000", "phone": "(02) 8123 4567", "email": "Office@Shop.example", "address": "1 Rizal St", "barangay": "Poblacion", "city": "Makati", "province": "Metro Manila"}

    def setUp(self):
        super().setUp()
        self.staff = [self.client_for(make_user(f"{r[:3].lower()}@shop.example", self.shop, r)) for r in ("Finance officer",)]

    def patch(self, client, **data):
        return client.patch(f"{API}business/", data, format="json")

    def logo(self, client, data=PNG):
        return client.post(f"{API}logo/", {"file": SimpleUploadedFile("logo.png", data)}, format="multipart")

    def test_the_admin_changes_the_details_but_not_the_name(self):
        r = self.patch(self.mine, **self.good, name="New name", plan="Trial")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["name"], r.json()["address"], r.json()["street"]), ("Corner Shop", "1 Rizal St, Poblacion, Makati, Metro Manila", "1 Rizal St"))
        self.shop.refresh_from_db(), self.other.refresh_from_db()
        self.assertEqual((self.shop.email, self.shop.plan, self.other.tin), ("office@shop.example", "Standard", ""))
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
    new = {"first_name": "Ana", "last_name": "Cruz", "email": "ana.cruz", "role": "Finance officer", "password": "typed-by-the-owner-1"}

    def test_the_owner_adds_edits_suspends_and_resets(self):
        r = self.post(self.mine, "staff", **self.new)
        self.assertEqual((r.status_code, r.json()["name"], r.json()["status"]), (201, "Cruz, Ana", "Invited"))
        pk, client = r.json()["id"], APIClient()
        log_in = lambda pw: client.post("/api/v1/auth/login/", {"email": "ana.cruz", "password": pw}, format="json").status_code
        self.assertEqual(log_in(self.new["password"]), 200)
        self.assertEqual(client.get(f"{API}receipts/").status_code, 200)
        self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"contact_number": "0917 123 4567", "role": "Finance officer"}, format="json").json()["role"], "Finance officer")
        again = "typed-by-the-owner-4"
        self.assertEqual([self.post(self.mine, f"staff/{pk}/password", password=p).status_code for p in ("", "short", again)], [400, 400, 204])
        self.assertEqual(log_in(again), 200)
        self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").json()["status"], "Suspended")
        self.assertEqual(log_in(again), 401)
        self.assertTrue(self.mine.get(f"{API}activity/").json())

    def test_staff_are_finance_officers_and_nothing_else(self):
        for change in ({"role": "Accounting admin"}, {"role": "School admin"}, {"role": "Cashier"}, {"role": "Accounting cashier"}, {"first_name": ""}, {"email": "owner@far.example"}, {"password": ""}):
            self.assertEqual(self.post(self.mine, "staff", **{**self.new, **change}).status_code, 400, change)

    def test_the_owner_reaches_neither_themselves_nor_another_business(self):
        theirs = self.post(self.theirs, "staff", **self.new).json()["id"]
        self.assertEqual(self.mine.get(f"{API}staff/").json(), [])
        for pk in (theirs, User.objects.get(email="owner@shop.example").pk):
            self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").status_code, 404)
            self.assertEqual(self.post(self.mine, f"staff/{pk}/password", password="typed-by-the-owner-4").status_code, 404)
        self.assertNotIn("Ana", str(self.mine.get(f"{API}activity/").json()))


class PayerTestCase(AccountingTestCase):
    LRN = "123456789012"

    def setUp(self):
        super().setUp()
        self.officer = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))
        self.ana = self.post(self.mine, "customers", name="De la Cruz, Ana", kind="Student", grade="Grade 1", code=self.LRN).json()
        self.ben = self.post(self.mine, "customers", name="Canteen", kind="Customer").json()

    def give(self, person, client=None, username=None, password="typed-by-office-1"):
        return self.post(client or self.officer, f"customers/{person['id']}/login", username=username or f"payer-{person['code']}".lower(), password=password)

    def bill(self, person, price="500.00"):
        return self.post(self.mine, "invoices", customer_id=person["id"], issue_date=str(self.today), due_date=str(self.today),
                         lines=[{"description": "Tuition", "quantity": "1", "unit_price": price}]).json()

    def payer(self, person):
        self.give(person)
        return self.client_for(User.objects.get(payer=person["id"]))


class PayerLoginTests(PayerTestCase):
    def test_the_office_types_the_log_in_and_it_works_at_once(self):
        self.assertEqual([self.give(self.ana, password=p).status_code for p in ("short", "12345678901")], [400, 400])
        self.assertEqual(self.give(self.ana, username=self.LRN).status_code, 400)  # kept for the student of a School Information System
        self.assertEqual(self.give(self.ana).status_code, 204)
        client = APIClient()
        r = client.post("/api/v1/auth/login/", {"email": f"payer-{self.LRN}", "password": "typed-by-office-1"}, format="json")
        self.assertEqual((r.status_code, r.json()["role"]), (200, "Payer"))
        self.assertEqual(client.get(f"{API}my-account/").status_code, 200)
        self.assertEqual({c["name"]: c["login"] for c in self.officer.get(f"{API}customers/").json()}, {"De la Cruz, Ana": f"payer-{self.LRN}", "Canteen": ""})

    def test_asking_again_gives_a_new_password_not_a_second_log_in(self):
        self.give(self.ana)
        user = User.objects.get(payer=self.ana["id"])
        old = user.password
        self.assertEqual(self.give(self.ana, username="ana", password="typed-by-office-2").status_code, 204)
        user.refresh_from_db()
        self.assertEqual((user.email, user.check_password("typed-by-office-2")), ("ana", True))
        self.assertNotEqual(user.password, old)
        self.assertEqual(User.objects.filter(groups__name="Payer").count(), 1)

    def test_a_username_used_at_another_school_is_refused(self):
        far = self.post(self.theirs, "customers", name="De la Cruz, Ana", kind="Student", grade="Grade 1", code=self.LRN).json()
        self.assertEqual(self.give(far, self.theirs).status_code, 204)
        r = self.give(self.ana)
        self.assertEqual((r.status_code, list(r.json())), (400, ["username"]))

    def test_only_the_office_of_the_same_school_gives_log_ins(self):
        self.assertEqual(self.give(self.ana, self.theirs).status_code, 404)
        self.assertEqual(self.give(self.ben, self.payer(self.ana)).status_code, 403)
        self.assertFalse(User.objects.filter(payer=self.ben["id"]).exists())

    def test_a_payer_sees_their_own_bills_and_payments_and_nothing_else(self):
        bill = self.bill(self.ana)
        self.bill(self.ben, "900.00")
        self.post(self.mine, "receipts", invoice_id=bill["id"], amount="200.00", method="Cash")
        self.post(self.mine, "receipts", customer_id=self.ben["id"], amount="70.00", method="Cash", description="Rent")
        wrong = self.post(self.mine, "receipts", customer_id=self.ana["id"], amount="10.00", method="Cash", description="Books").json()
        self.post(self.mine, f"receipts/{wrong['id']}/void", reason="office note")
        ana = self.payer(self.ana)
        r = ana.get(f"{API}my-account/")
        a = r.json()
        self.assertEqual((a["school"]["name"], a["payer"]["name"], a["total_paid"], a["owes"]), ("Corner Shop", "De la Cruz, Ana", "200.00", "300.00"))
        self.assertEqual([(i["number"], i["paid"], i["balance"]) for i in a["invoices"]], [(bill["number"], "200.00", "300.00")])
        self.assertEqual([(x["amount"], x["voided"]) for x in a["receipts"]], [("10.00", True), ("200.00", False)])
        self.assertNotIn("office note", r.content.decode())
        self.assertNotIn("Canteen", r.content.decode())
        self.assertEqual(ana.post(f"{API}my-account/", {}, format="json").status_code, 405)
        self.assertEqual(ana.get(f"{API}logo/").status_code, self.mine.get(f"{API}logo/").status_code)
        self.assertEqual(ana.post(f"{API}logo/", {}, format="json").status_code, 403)

    def test_staff_have_no_page_of_their_own_and_a_payer_role_without_a_record_sees_nothing(self):
        self.assertEqual(self.officer.get(f"{API}my-account/").status_code, 403)
        self.assertEqual(self.client_for(make_user("lost@shop.example", self.shop, "Payer")).get(f"{API}my-account/").status_code, 404)

    def test_the_log_in_follows_a_corrected_name(self):
        self.give(self.ana)
        self.mine.patch(f"{API}customers/{self.ana['id']}/", {"name": "De la Cruz, Anna"}, format="json")
        self.assertEqual(User.objects.get(payer=self.ana["id"]).name, "De la Cruz, Anna")
        row = {"lrn": self.LRN, "last_name": "De la Cruz", "first_name": "Annie", "grade": "Grade 2"}
        self.assertEqual(self.post(self.mine, "customers/import", students=[row]).status_code, 200)
        self.assertEqual(User.objects.get(payer=self.ana["id"]).name, "De la Cruz, Annie")


class RemoveCustomerTests(PayerTestCase):
    def remove(self, person, client=None):
        return (client or self.officer).delete(f"{API}customers/{person['id']}/")

    def names(self, query=""):
        return [c["name"] for c in self.officer.get(f"{API}customers/{query}").json()]

    def test_someone_without_records_is_deleted_with_their_log_in(self):
        self.give(self.ana)
        self.assertEqual(self.remove(self.ana).json(), {"kept": False})
        self.assertFalse(Customer.objects.filter(pk=self.ana["id"]).exists())
        self.assertFalse(User.objects.filter(email=f"payer-{self.LRN}").exists())
        self.assertEqual((self.names(), self.names("?removed=1")), (["Canteen"], []))
        self.assertTrue(AuditEvent.objects.filter(school=self.shop, text__contains="removed De la Cruz, Ana").exists())

    def test_someone_with_a_bill_leaves_the_lists_but_the_bill_stays_and_can_be_paid(self):
        bill, client = self.bill(self.ana), self.payer(self.ana)
        self.assertEqual({c["name"]: c["has_records"] for c in self.officer.get(f"{API}customers/").json()}, {"De la Cruz, Ana": True, "Canteen": False})
        self.assertEqual(self.remove(self.ana).json(), {"kept": True})
        self.assertEqual((self.names(), self.names("?removed=1")), (["Canteen"], ["De la Cruz, Ana"]))
        self.assertIn(client.get(f"{API}my-account/").status_code, (401, 403))
        self.assertFalse(User.objects.filter(email=f"payer-{self.LRN}").exists())
        paid = self.post(self.officer, "receipts", invoice_id=bill["id"], amount="100.00", method="Cash")
        self.assertEqual((paid.status_code, paid.json()["payer"]), (201, "De la Cruz, Ana"))
        for path, data in (("invoices", {"customer_id": self.ana["id"], "issue_date": str(self.today), "due_date": str(self.today),
                                         "lines": [{"description": "Books", "quantity": "1", "unit_price": "5"}]}),
                           ("receipts", {"customer_id": self.ana["id"], "amount": "5", "method": "Cash", "description": "Books"}),
                           (f"customers/{self.ana['id']}/login", {"username": "ana", "password": "typed-by-office-1"})):
            self.assertEqual(self.post(self.officer, path, **data).status_code, 404, path)

    def test_the_lrn_of_someone_removed_says_to_bring_them_back(self):
        self.bill(self.ana)
        self.remove(self.ana)
        again = self.post(self.officer, "customers", name="De la Cruz, Ana", kind="Student", grade="Grade 2", code=self.LRN)
        self.assertEqual(again.status_code, 400)
        self.assertIn("who was removed", again.content.decode())
        row = {"lrn": self.LRN, "last_name": "De la Cruz", "first_name": "Ana", "grade": "Grade 2"}
        listed = self.post(self.officer, "customers/import", students=[row])
        self.assertEqual(listed.status_code, 400)
        self.assertIn("who was removed", listed.content.decode())
        self.assertEqual(self.post(self.officer, f"customers/{self.ana['id']}/restore").status_code, 200)
        self.assertEqual((self.names(), self.names("?removed=1")), (["Canteen", "De la Cruz, Ana"], []))
        self.assertEqual(self.give(self.ana).status_code, 204)
        self.assertEqual(self.post(self.officer, "customers/import", students=[row]).json(), {"added": 0, "updated": 1})

    def test_only_the_office_of_the_same_school_removes_or_brings_back(self):
        self.bill(self.ana)
        self.assertEqual(self.remove(self.ana, self.theirs).status_code, 404)
        self.assertEqual(self.remove(self.ana, self.payer(self.ana)).status_code, 403)
        self.assertEqual(self.remove(self.ana, self.mine).status_code, 200)
        self.assertEqual(self.post(self.theirs, f"customers/{self.ana['id']}/restore").status_code, 404)
        self.assertEqual(self.theirs.get(f"{API}customers/?removed=1").json(), [])
        self.assertEqual(self.remove(self.ana).status_code, 404)  # already removed


class SupplyTests(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.officer = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))
        self.holder = self.post(self.officer, "supplies", name="ID holder", price="25.00", quantity=10).json()

    def sell(self, quantity, amount, supply=None, client=None, **line):
        return self.post(client or self.officer, "receipts", payer="Walk-in", method="Cash",
                         lines=[{"description": "ID holder", "amount": amount, "supply_id": supply or self.holder["id"], "quantity": quantity, **line}])

    def left(self):
        return Supply.objects.get(pk=self.holder["id"]).quantity

    def test_a_sale_takes_from_the_stock_and_voiding_puts_it_back_once(self):
        r = self.sell(3, "75.00")
        self.assertEqual((r.status_code, r.json()["description"], self.left()), (201, "ID holder (3 pcs)", 7))
        for status in (200, 400):
            self.assertEqual(self.post(self.mine, f"receipts/{r.json()['id']}/void", reason="Returned").status_code, status)
            self.assertEqual(self.left(), 10)

    def test_the_details_are_printed_after_the_name(self):
        for quantity, amount, printed in ((1, "25.00", "ID holder (Blue)"), (2, "50.00", "ID holder (2 pcs, Blue)")):
            self.assertEqual(self.sell(quantity, amount, details="Blue").json()["description"], printed)
        self.assertEqual(self.sell(1, "25.00", details="x" * 81).status_code, 400)

    def test_other_items_leave_the_stock_alone(self):
        r = self.post(self.officer, "receipts", payer="Ana", method="Cash", lines=[
            {"description": "Tuition Fee", "amount": "500.00"}, {"description": "x", "amount": "25.00", "supply_id": self.holder["id"]}])
        self.assertEqual((r.json()["amount"], r.json()["description"], self.left()), ("525.00", "Tuition Fee, ID holder", 9))

    def test_never_more_than_is_left_even_over_two_lines(self):
        self.assertEqual(self.sell(11, "275.00").status_code, 400)
        line = {"description": "ID holder", "amount": "150.00", "supply_id": self.holder["id"], "quantity": 6}
        self.assertEqual(self.post(self.officer, "receipts", payer="Ana", method="Cash", lines=[line, line]).status_code, 400)
        self.assertEqual((self.left(), Receipt.objects.count()), (10, 0))

    def test_an_old_price_is_refused(self):
        url = f"{API}supplies/{self.holder['id']}/"
        r = self.officer.patch(url, {"price": "30.00", "quantity": 999}, format="json")
        self.assertEqual((r.json()["price"], r.json()["quantity"]), ("30.00", 10))  # the stock has its own address
        self.assertEqual((self.sell(1, "25.00").status_code, self.sell(1, "30.00").status_code, self.left()), (400, 201, 9))

    def test_stock_is_added_and_taken_out_with_a_reason(self):
        path = f"supplies/{self.holder['id']}/stock"
        self.assertEqual(self.post(self.officer, path, change=5).json()["quantity"], 15)
        self.assertEqual([self.post(self.officer, path, **d).status_code for d in ({"change": -2}, {"change": 0}, {"change": -16, "reason": "Lost"}, {"change": 1_000_000})], [400] * 4)
        self.assertEqual(self.post(self.mine, path, change=-2, reason="Damaged").json()["quantity"], 13)
        self.assertTrue(AuditEvent.objects.filter(text__contains="took out 2 ID holder (Damaged), 13 now in stock").exists())

    def test_a_name_is_used_once(self):
        self.assertEqual(self.post(self.mine, "supplies", name="id HOLDER", price="1").status_code, 400)
        self.assertEqual(self.post(self.theirs, "supplies", name="ID holder", price="1").status_code, 201)

    def test_a_removed_supply_stays_on_its_receipts(self):
        receipt = self.sell(2, "50.00").json()
        self.assertEqual(self.officer.delete(f"{API}supplies/{self.holder['id']}/").status_code, 204)
        self.assertEqual(self.sell(1, "25.00").status_code, 400)
        self.assertEqual(self.mine.get(f"{API}receipts/").json()[0]["lines"], [{"description": "ID holder (2 pcs)", "amount": "50.00"}])
        self.assertEqual(self.post(self.mine, f"receipts/{receipt['id']}/void", reason="Wrong").status_code, 200)

    def test_another_school_never_reaches_it(self):
        url = f"{API}supplies/{self.holder['id']}/"
        self.assertEqual(self.theirs.get(f"{API}supplies/").json(), [])
        self.assertEqual([self.theirs.patch(url, {"price": "1"}, format="json").status_code, self.theirs.delete(url).status_code,
                          self.theirs.post(url + "stock/", {"change": 1}, format="json").status_code], [404] * 3)
        self.assertEqual((self.sell(1, "25.00", client=self.theirs).status_code, self.left()), (400, 10))


class TrialTests(AccountingTestCase):
    """Everything is open for 30 days; after that only what Overview shows."""

    def setUp(self):
        super().setUp()
        self.set_trial(30)

    def set_trial(self, days):
        School.objects.filter(pk=self.shop.pk).update(plan="Trial", trial_ends_on=self.today + timedelta(days=days), upgrade_requested_at=None)
        self.mine = self.client_for(User.objects.get(email="owner@shop.example"))

    def status(self, path, method="get", **data):
        return getattr(self.mine, method)(f"{API}{path}", data, format="json").status_code

    PAGES = ("receipts/", "customers/", "supplies/", "registrations/", "employees/", "staff/", "expenses/", "suppliers/", "payrolls/",
             "activity/", "employee-registrations/")

    def test_everything_is_open_during_the_trial(self):
        self.set_trial(0)  # the last day
        for path in (*self.PAGES, "business/", "summary/", "invoices/", f"report/?start={self.today}&end={self.today}"):
            self.assertEqual(self.status(path), 200, path)
        self.assertEqual(self.status("customers/", "post", name="Juan"), 201)

    def test_after_the_trial_only_overview_is_left(self):
        self.set_trial(-1)
        for path in ("business/", "summary/", "invoices/"):
            self.assertEqual(self.status(path), 200, path)
        for path in (*self.PAGES, f"report/?start={self.today}&end={self.today}"):
            self.assertEqual(self.status(path), 403, path)
        for path in ("customers/", "invoices/"):
            self.assertEqual(self.status(path, "post"), 403, path)
        self.assertEqual(self.status("business/", "patch", tin="123-456-789-000"), 403)
        r = self.mine.post(f"{API}upgrade-request/")
        self.assertEqual((r.status_code, r.json()["upgrade_requested"], r.json()["trial_over"]), (200, True, True))

    def test_the_standard_plan_opens_everything_and_answers_the_request(self):
        self.mine.post(f"{API}upgrade-request/")
        self.shop.refresh_from_db()
        self.assertIsNotNone(self.shop.upgrade_requested_at)
        school_services.set_school_plan(actor=None, school=self.shop, plan="Standard")
        self.mine = self.client_for(User.objects.get(email="owner@shop.example"))
        self.assertEqual((self.status("expenses/"), self.status(f"report/?start={self.today}&end={self.today}"), self.shop.upgrade_requested_at), (200, 200, None))
        school_services.set_school_plan(actor=None, school=self.shop, plan="Trial")  # back again: a fresh 30 days
        self.assertEqual(self.shop.trial_days_left, 30)

    def test_the_migration_gives_old_trial_accounts_30_days_from_that_day(self):
        School.objects.update(trial_ends_on=None)
        import_module("schools.migrations.0012_trial").start_trials(apps, None)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.trial_days_left, 30)


class DemoTests(AccountingTestCase):
    def start(self, client, role="admin"):
        return client.post("/api/v1/auth/demo/", {"role": role}, format="json")

    def test_each_visitor_gets_a_private_school_with_sample_data(self):
        first, second = APIClient(), APIClient()
        a, b = self.start(first), self.start(second)
        self.assertEqual((a.status_code, a.data["role"], a.data["is_demo"]), (200, "Accounting admin", True))
        self.assertNotEqual(a.data["school"], b.data["school"])
        self.assertEqual(len(first.get(API + "customers/").data), 12)
        self.assertTrue(first.get(API + "receipts/").data)
        self.assertFalse(Customer.objects.filter(school=self.shop).exists())

    def test_the_browser_sends_the_refresh_cookie_to_the_demo(self):
        self.assertTrue("/api/v1/auth/demo/".startswith(settings.AUTH_COOKIE_REFRESH_PATH))

    def test_switching_role_keeps_the_same_school(self):
        client = APIClient()
        school = self.start(client).data["school"]
        finance = self.start(client, "finance")
        self.assertEqual((finance.data["school"], finance.data["role"]), (school, "Finance officer"))

    def test_old_demos_are_erased_and_real_schools_are_not(self):
        self.start(APIClient())
        old = School.objects.get(is_demo=True)
        School.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=25))
        self.start(APIClient())
        self.assertFalse(School.objects.filter(pk=old.pk).exists())
        self.assertEqual(School.objects.filter(is_demo=False).count(), 2)

    def test_the_super_admin_never_sees_demos(self):
        self.start(APIClient())
        boss = User.objects.create_superuser("boss@lets.example", "Str0ng!pass")
        client = self.client_for(boss)
        self.assertEqual({s["name"] for s in client.get("/api/v1/schools/").data}, {"Corner Shop", "Far Shop"})
        self.assertFalse([u for u in client.get("/api/v1/users/").data if u["email"].startswith("demo-")])
        self.assertFalse([e for e in client.get("/api/v1/activity/").data if "Demo Academy" in e["text"]])

    def age(self, hours):
        School.objects.filter(is_demo=True).update(created_at=timezone.now() - timedelta(hours=hours))

    def test_a_demo_stops_taking_changes_but_can_still_be_read(self):
        client = APIClient()
        self.start(client)
        add = lambda n: client.post(API + "suppliers/", {"name": f"Supplier {n}"}, format="json")
        with patch("accounts.throttles.DEMO_CHANGES", 3):
            too_many = client.post(API + "customers/import/", {"students": [{}] * 4}, format="json")
            self.assertEqual((too_many.status_code, "has 3 left" in too_many.data["detail"]), (403, True))  # a list costs as much as it holds
            self.assertEqual([add(n).status_code for n in range(4)], [201, 201, 201, 403])
            self.assertEqual(client.get(API + "customers/").status_code, 200)
            self.assertEqual(self.start(client, "finance").status_code, 200)
            self.assertEqual(client.post(API + "suppliers/", {"name": "More"}, format="json").status_code, 403)  # the other role shares the count
            self.assertEqual([self.mine.post(API + "suppliers/", {"name": f"Real {n}"}, format="json").status_code for n in range(5)], [201] * 5)

    def test_a_log_in_made_in_a_demo_never_takes_a_real_name(self):
        client = APIClient()
        school = self.start(client).data["school"]
        add = lambda first: client.post(API + "customers/", {"kind": "Customer", "last_name": "Cruz", "first_name": first, "username": "Owner@RealSchool.example", "password": "Str0ng!pass"}, format="json")
        self.assertEqual([add("Ana").status_code, add("Ben").status_code], [201, 201])
        made = User.objects.filter(school=school, groups__name=roles.PAYER).order_by("id")
        self.assertEqual([u.email for u in made], [f"owner.demo-{school}", f"owner.demo-{school}-2"])
        self.assertFalse(account_selectors.email_taken("owner@realschool.example"))
        account_services.update_school_user(actor=None, user=made[0], data={"email": made[0].email})  # saved again unchanged
        account_services.update_school_user(actor=None, user=made[1], data={"email": "maria"})
        self.assertEqual([u.email for u in made.all()], [f"owner.demo-{school}", f"maria.demo-{school}"])

    def test_a_demo_is_safe_for_its_first_hour(self):
        with patch("accounting.demo.MAX_DEMOS", 2):
            self.assertEqual([self.start(APIClient()).status_code for _ in range(3)], [200, 200, 409])
            self.assertEqual(School.objects.filter(is_demo=True).count(), 2)
            self.age(2)
            self.assertEqual(self.start(APIClient()).status_code, 200)
            self.assertEqual(School.objects.filter(is_demo=True).count(), 2)

    def test_a_demo_that_cannot_be_erased_does_not_stop_new_ones(self):
        self.start(APIClient())
        self.age(25)
        for error in (ValidationError("named elsewhere"), IntegrityError("in use")):
            with patch("accounting.demo.backup.erase", side_effect=error):
                self.assertEqual(self.start(APIClient()).status_code, 200)

    def test_ten_demos_an_hour_from_one_address(self):
        codes = [self.start(APIClient()).status_code for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [429])

    def test_only_the_two_demo_roles(self):
        self.assertEqual(self.start(APIClient(), "payer").status_code, 400)
