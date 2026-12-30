from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounting.models import Invoice, Receipt
from accounts.models import AuditEvent, User
from accounts.tests import make_user, sign_in_as
from schools.models import School

API = "/api/v1/accounting/"


class AccountingTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.shop, self.other = (School.objects.create(name=n, product=School.Product.ACCOUNTING) for n in ("Corner Shop", "Far Shop"))
        self.mine = self.client_for(make_user("owner@shop.example", self.shop, "Business owner"))
        self.theirs = self.client_for(make_user("owner@far.example", self.other, "Business owner"))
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
                     make_user("crossed@a.example", school, "Business owner"), make_user("root", superuser=True)):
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
        for name in ("summary", "customers", "suppliers", "expenses", "staff", "activity"):
            self.assertEqual(self.till.get(f"{API}{name}/").status_code, 403, name)
        for path in ("invoices", "customers", "expenses", "staff", f"invoices/{inv['id']}/void", f"receipts/{receipt['id']}/void"):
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
        for change in ({"role": "Business owner"}, {"role": "School admin"}, {"role": "Cashier"}, {"first_name": ""}, {"email": "owner@far.example"}):
            self.assertEqual(self.post(self.mine, "staff", **{**self.new, **change}).status_code, 400, change)

    def test_the_owner_reaches_neither_themselves_nor_another_business(self):
        theirs = self.post(self.theirs, "staff", **self.new).json()["id"]
        self.assertEqual(self.mine.get(f"{API}staff/").json(), [])
        for pk in (theirs, User.objects.get(email="owner@shop.example").pk):
            self.assertEqual(self.mine.patch(f"{API}staff/{pk}/", {"status": "Suspended"}, format="json").status_code, 404)
            self.assertEqual(self.post(self.mine, f"staff/{pk}/password").status_code, 404)
        self.assertNotIn("Ana", str(self.mine.get(f"{API}activity/").json()))
