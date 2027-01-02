from decimal import Decimal as D

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from accounting.models import Expense
from accounting.tests import API, AccountingTestCase
from accounts.models import AuditEvent, User
from accounts.tests import make_user
from payroll import rates
from payroll.models import Employee, EmployeeRegistration, Payroll, Payslip
from schools.models import School


class RateTests(SimpleTestCase):
    def test_sss_follows_the_table_of_circular_2024_006(self):
        for salary, credit, employee, employer in [
            ("4000", 5000, "250", "510"), ("5249.99", 5000, "250", "510"), ("5250", 5500, "275", "560"), ("14749.99", 14500, "725", "1460"),
            ("14750", 15000, "750", "1530"), ("20249.99", 20000, "1000", "2030"), ("20250", 20500, "1025", "2080"), ("25000", 25000, "1250", "2530"),
            ("34749.99", 34500, "1725", "3480"), ("34750", 35000, "1750", "3530"), ("200000", 35000, "1750", "3530"),
        ]:
            got = rates.contributions(D(salary))
            self.assertEqual((rates.salary_credit(D(salary)), got["sss"], got["sss_employer"]), (credit, D(employee), D(employer)), salary)

    def test_philhealth_and_pagibig_have_a_floor_and_a_ceiling(self):
        for salary, philhealth, pagibig, pagibig_employer in [("8000", "250", "160", "160"), ("1500", "250", "15", "30"), ("25000", "625", "200", "200"), ("150000", "2500", "200", "200")]:
            got = rates.contributions(D(salary))
            self.assertEqual((got["philhealth"], got["philhealth_employer"], got["pagibig"], got["pagibig_employer"]), (D(philhealth), D(philhealth), D(pagibig), D(pagibig_employer)), salary)

    def test_tax_follows_the_bir_tables(self):
        for taxable, part, tax in [
            ("20833", "Whole month", "0"), ("20933", "Whole month", "15"), ("33333", "Whole month", "1875"), ("66667", "Whole month", "8541.80"),
            ("166667", "Whole month", "33541.80"), ("666667", "Whole month", "183541.80"), ("10417", "First half", "0"), ("16667", "Second half", "937.50"),
            ("33333", "First half", "4270.70"), ("83333", "First half", "16770.70"), ("333433", "First half", "91805.70"), ("-50", "First half", "0"),
        ]:
            self.assertEqual(rates.withholding_tax(D(taxable), part), D(tax), (taxable, part))

    def test_two_halves_make_the_whole(self):
        self.assertEqual((rates.share(D("250.01"), "First half"), rates.share(D("250.01"), "Second half")), (D("125.00"), D("125.01")))


class PayrollTestCase(AccountingTestCase):
    def setUp(self):
        super().setUp()
        self.officer = self.client_for(make_user("fin@shop.example", self.shop, "Finance officer"))
        self.their_officer = self.client_for(make_user("fin@far.example", self.other, "Finance officer"))

    def hire(self, name="Reyes, Ana", salary="30000", client=None, **data):
        r = self.post(client or self.officer, "employees", **{"name": name, "position": "Teacher", "monthly_salary": salary, **data})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def prepare(self, part="First half", month="2027-01-05", client=None, pay_date="2027-01-31"):
        return self.post(client or self.officer, "payrolls", month=month, part=part, pay_date=pay_date)

    def edit(self, slip, client=None, **data):
        return (client or self.officer).patch(f"{API}payslips/{slip['id']}/", data, format="json")

    def finalize(self, payroll, client=None, **data):
        return self.post(client or self.mine, f"payrolls/{payroll['id']}/finalize", seen=payroll["updated_at"], **data)

    def give(self, employee, client=None, username=None, password="typed-by-office-1"):
        return self.post(client or self.officer, f"employees/{employee['id']}/login", username=username or employee["code"], password=password)

    def employee_client(self, employee, by=None):
        self.give(employee, by)
        return self.client_for(User.objects.get(payroll_employee=employee["id"]))


class PayrollTests(PayrollTestCase):
    def test_a_payslip_is_computed_from_the_monthly_salary(self):
        self.hire()
        r = self.prepare("Whole month")
        self.assertEqual(r.status_code, 201, r.content)
        p = r.json()
        self.assertEqual((p["number"], p["start"], p["end"], p["status"]), ("PR-0001", "2027-01-01", "2027-01-31", "Draft"))
        [s] = p["payslips"]
        # taxable 30,000 - 1,500 - 750 - 200 = 27,550, so 15% of 6,717
        self.assertEqual([s[k] for k in ("basic", "sss", "philhealth", "pagibig", "tax", "net")], ["30000.00", "1500.00", "750.00", "200.00", "1007.55", "26542.45"])
        self.assertEqual({g["agency"]: g["total"] for g in p["government"]}, {"SSS": "4530.00", "PhilHealth": "1500.00", "Pag-IBIG": "400.00", "BIR withholding tax": "1007.55"})

    def test_what_the_office_types_changes_the_pay_and_the_tax(self):
        self.hire()
        [s] = self.prepare("Whole month").json()["payslips"]
        r = self.edit(s, absences="1000", overtime="2000", allowance="500", loans="300", other_deductions="100", note="Uniform", net="999999", tax="0")
        self.assertEqual(r.status_code, 200, r.content)
        [s] = r.json()["payslips"]
        # taxable 28,550: the allowance is not taxed; tax and net cannot be typed
        self.assertEqual((s["gross"], s["tax"], s["net"], s["note"]), ("31500.00", "1157.55", "27492.45", "Uniform"))
        for bad in ({"absences": "30000.01"}, {"loans": "40000"}, {"loans": "-1"}):
            self.assertEqual(self.edit(s, **bad).status_code, 400, bad)

    def test_a_minimum_wage_earner_pays_no_tax(self):
        self.hire(minimum_wage=True)
        self.assertEqual(self.prepare("Whole month").json()["payslips"][0]["tax"], "0.00")

    def test_two_halves_take_one_month_of_contributions(self):
        self.hire(salary="20501")
        first, second = (self.prepare(part).json() for part in ("First half", "Second half"))
        self.assertEqual((first["end"], second["start"], second["end"]), ("2027-01-15", "2027-01-16", "2027-01-31"))
        a, b = first["payslips"][0], second["payslips"][0]
        for field, whole in (("basic", "20501"), ("sss", "1025"), ("sss_employer", "2080"), ("philhealth", "512.53"), ("pagibig", "200")):
            self.assertEqual(D(a[field]) + D(b[field]), D(whole), field)

    def test_nobody_is_paid_twice_for_the_same_days(self):
        self.assertEqual(self.prepare().status_code, 400)  # no employees yet
        self.hire()
        first = self.prepare().json()
        self.assertEqual(self.prepare("Whole month").status_code, 400)
        self.assertEqual(self.prepare("Second half").status_code, 201)
        self.hire("Late, Leo")
        self.assertEqual([s["name"] for s in self.prepare().json()["payslips"]], ["Late, Leo"])
        self.finalize(first)
        self.post(self.mine, f"payrolls/{first['id']}/void")
        self.assertEqual([s["name"] for s in self.prepare().json()["payslips"]], ["Reyes, Ana"])

    def test_only_the_admin_finalizes_and_only_what_they_saw(self):
        self.hire()
        p = self.prepare("Whole month").json()
        self.assertEqual(self.finalize(p, self.officer).status_code, 403)
        self.edit(p["payslips"][0], overtime="5000")
        self.assertEqual(self.finalize(p).status_code, 400)  # it changed after the admin opened it
        p = self.mine.get(f"{API}payrolls/{p['id']}/").json()
        r = self.finalize(p, paid_with="Bank")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "Final"), r.content)
        self.assertEqual(self.finalize(p).status_code, 400)
        self.assertEqual(self.edit(p["payslips"][0], overtime="1").status_code, 400)
        self.assertEqual(self.officer.delete(f"{API}payslips/{p['payslips'][0]['id']}/").status_code, 400)
        self.assertEqual(self.officer.delete(f"{API}payrolls/{p['id']}/").status_code, 400)
        self.assertEqual(self.post(self.officer, f"payrolls/{p['id']}/void").status_code, 403)

    def test_the_admin_reads_a_payroll_but_never_makes_or_changes_one(self):
        self.hire(), self.hire("Cruz, Ben")
        self.assertEqual(self.prepare(client=self.mine).status_code, 403)
        p = self.prepare().json()
        slip = p["payslips"][0]
        self.assertEqual(self.mine.get(f"{API}payrolls/{p['id']}/").status_code, 200)
        self.assertEqual([self.mine.delete(f"{API}payslips/{slip['id']}/").status_code, self.mine.delete(f"{API}payrolls/{p['id']}/").status_code], [403] * 2)
        p = self.edit(slip, self.mine, overtime="1").json()  # but changes amounts, like the finance officer
        self.assertEqual(self.finalize(p).status_code, 200)

    def test_a_final_payroll_is_an_expense_and_voiding_it_takes_both_back(self):
        self.hire()
        p = self.prepare("Whole month").json()
        self.finalize(p, paid_with="Cash")
        government, salaries = self.mine.get(f"{API}expenses/").json()
        self.assertEqual((salaries["category"], salaries["amount"], salaries["status"]), ("Salaries", "26542.45", "Paid"))
        self.assertEqual((government["category"], government["amount"], government["due_date"], government["balance"]), ("Taxes and fees", "7437.55", "2027-02-10", "7437.55"))
        self.assertEqual(self.summary()["months"][-1]["spent"], "26542.45")
        self.assertEqual(self.post(self.mine, f"expenses/{government['id']}/void").status_code, 400)  # only with its payroll
        self.assertEqual(self.post(self.mine, f"payrolls/{p['id']}/void").json()["status"], "Void")
        self.assertEqual(set(Expense.objects.values_list("voided", flat=True)), {True})
        self.assertEqual((self.summary()["months"][-1]["spent"], self.summary()["payable"]), ("0.00", "0.00"))
        self.assertEqual(self.post(self.mine, f"payrolls/{p['id']}/void").status_code, 400)

    def test_a_new_salary_changes_drafts_but_never_a_final_payroll(self):
        ana = self.hire()
        final = self.prepare("First half").json()
        self.finalize(final)
        draft = self.prepare("Second half").json()
        self.assertEqual(self.officer.patch(f"{API}employees/{ana['id']}/", {"monthly_salary": "40000"}, format="json").status_code, 200)
        basics = [self.mine.get(f"{API}payrolls/{p['id']}/").json()["payslips"][0]["basic"] for p in (final, draft)]
        self.assertEqual(basics, ["15000.00", "20000.00"])
        self.assertEqual(self.finalize(draft).status_code, 400)  # it is not what the admin saw
        self.assertTrue(AuditEvent.objects.filter(text__endswith="changed the salary of Reyes, Ana").exists())

    def test_someone_is_taken_out_of_a_draft_and_a_draft_is_deleted(self):
        self.hire(), self.hire("Cruz, Ben")
        p = self.prepare().json()
        left = self.officer.delete(f"{API}payslips/{p['payslips'][0]['id']}/").json()
        self.assertEqual([s["name"] for s in left["payslips"]], ["Reyes, Ana"])
        self.assertEqual(self.officer.delete(f"{API}payslips/{left['payslips'][0]['id']}/").status_code, 400)
        self.assertEqual(self.officer.delete(f"{API}payrolls/{p['id']}/").status_code, 204)
        self.assertEqual((Payroll.objects.count(), Payslip.objects.count()), (0, 0))

    def test_deductions_above_the_pay_stop_the_payroll(self):
        self.hire(salary="400")
        p = self.prepare("Whole month").json()
        self.assertEqual(self.finalize(p).status_code, 400)
        self.assertEqual(Expense.objects.count(), 0)

    def test_bad_payrolls_are_refused(self):
        self.hire()
        for bad in ({"part": "Weekly"}, {"month": "soon"}, {"pay_date": "2026-12-31"}):
            self.assertEqual(self.post(self.officer, "payrolls", **{"month": "2027-01-01", "part": "First half", "pay_date": "2027-01-15", **bad}).status_code, 400, bad)


class EmployeeTests(PayrollTestCase):
    def test_ids_run_per_school_and_bad_details_are_refused(self):
        self.assertEqual([self.hire()["code"], self.hire("Cruz, Ben")["code"], self.hire(client=self.theirs)["code"]], ["EMP-0001", "EMP-0002", "EMP-0001"])
        for bad in ({"monthly_salary": "0"}, {"position": ""}, {"sss_no": "123"}, {"tin": "abc"}):
            self.assertEqual(self.post(self.officer, "employees", **{"name": "X, Y", "position": "Guard", "monthly_salary": "15000", **bad}).status_code, 400, bad)

    def test_an_employee_logs_in_and_sees_only_their_own_final_payslips(self):
        ana, ben = self.hire(), self.hire("Cruz, Ben", "90000")
        self.assertEqual(self.give(ana).status_code, 204)
        login = APIClient().post("/api/v1/auth/login/", {"email": "EMP-0001", "password": "typed-by-office-1"}, format="json")
        self.assertEqual((login.status_code, login.json()["role"]), (200, "Employee"))
        client = self.employee_client(ana)
        p = self.prepare().json()
        self.assertEqual(client.get(f"{API}my-payslips/").json()["payslips"], [])  # a draft is not shown
        self.finalize(p)
        mine = client.get(f"{API}my-payslips/").json()
        self.assertEqual((mine["employee"]["name"], [(s["name"], s["number"]) for s in mine["payslips"]]), ("Reyes, Ana", [("Reyes, Ana", "PR-0001")]))
        self.assertEqual(client.get(f"{API}logo/").status_code, 204)  # allowed, but there is none
        for path in ("employees", "payrolls", f"payrolls/{p['id']}", "customers", "expenses", "summary", "business", "my-account", "employee-registrations"):
            self.assertEqual(client.get(f"{API}{path}/").status_code, 403, path)
        self.assertEqual(client.get("/api/v1/school/").status_code, 403)
        self.post(self.mine, f"payrolls/{p['id']}/void")
        self.assertEqual(client.get(f"{API}my-payslips/").json()["payslips"], [])
        self.assertEqual(self.officer.get(f"{API}my-payslips/").status_code, 403)
        self.assertEqual(ben["code"], "EMP-0002")

    def test_removing_keeps_payslips_and_deletes_the_log_in(self):
        ana, ben = self.hire(), self.hire("Cruz, Ben")
        self.give(ana)
        p = self.prepare().json()
        self.officer.delete(f"{API}payslips/{next(s['id'] for s in p['payslips'] if s['name'] == 'Cruz, Ben')}/")
        self.assertEqual([self.officer.delete(f"{API}employees/{e['id']}/").json()["kept"] for e in (ana, ben)], [True, False])
        self.assertFalse(User.objects.filter(email__iexact="EMP-0001").exists())
        self.assertEqual(self.officer.get(f"{API}employees/").json(), [])
        self.assertEqual([e["name"] for e in self.officer.get(f"{API}employees/?removed=1").json()], ["Reyes, Ana"])
        self.assertEqual(self.post(self.officer, f"employees/{ana['id']}/restore").status_code, 200)
        self.assertEqual(len(self.officer.get(f"{API}employees/").json()), 1)

    def test_the_position_finance_officer_opens_the_system_and_only_the_admin_gives_it(self):
        ana = self.hire()
        for made in (self.post(self.officer, "employees", name="X, Y", position="finance OFFICER", monthly_salary="1"),
                     self.officer.patch(f"{API}employees/{ana['id']}/", {"position": "Finance officer"}, format="json")):
            self.assertEqual(made.status_code, 400)
        self.give(ana)
        login = lambda: User.objects.get(payroll_employee=ana["id"])
        for position in ("finance officer", "Teacher", "Finance officer"):
            self.assertEqual(self.mine.patch(f"{API}employees/{ana['id']}/", {"position": position}, format="json").status_code, 200)
            self.assertEqual(login().role, "Employee" if position == "Teacher" else "Finance officer")
        # another finance officer edits the salary, but never takes over, removes or demotes
        self.assertEqual(self.officer.patch(f"{API}employees/{ana['id']}/", {"monthly_salary": "31000"}, format="json").status_code, 200)
        self.assertEqual(self.officer.patch(f"{API}employees/{ana['id']}/", {"position": "Guard"}, format="json").status_code, 400)
        self.assertEqual((self.give(ana).status_code, self.officer.delete(f"{API}employees/{ana['id']}/").status_code), (400, 400))
        self.assertEqual(self.give(ana, self.mine).status_code, 204)
        self.assertEqual(self.client_for(login()).get(f"{API}summary/").status_code, 200)

    def test_the_office_types_the_username_and_password(self):
        log_in = lambda name, pw: APIClient().post("/api/v1/auth/login/", {"email": name, "password": pw}, format="json")
        new = {"name": "Cruz, Ben", "position": "Guard", "monthly_salary": "15000"}
        for bad in ({"username": "ben.cruz"}, {"password": "typed-by-office-1"}, {"username": "ben.cruz", "password": "short"}, {"username": "b c", "password": "typed-by-office-1"},
                    {"username": "FIN@far.example", "password": "typed-by-office-1"}):  # the last one is a user of another school
            self.assertEqual(self.post(self.officer, "employees", **new, **bad).status_code, 400, bad)
        self.assertEqual(self.post(self.mine, "employees", **{**new, "position": "Finance officer"}).status_code, 400)  # needs a log in to work
        self.assertFalse(Employee.objects.exists())
        ben = self.hire(**new, username="Ben.Cruz", password="typed-by-office-1")
        self.assertNotIn("password", ben)
        self.assertEqual(log_in("ben.cruz", "typed-by-office-1").json()["role"], "Employee")
        self.assertEqual(self.give(ben, username="fin@shop.example").status_code, 400)
        self.assertEqual(self.give(ben, username="ben", password="typed-by-office-2").status_code, 204)
        self.assertEqual([log_in(*pair).status_code for pair in (("ben.cruz", "typed-by-office-1"), ("ben", "typed-by-office-1"), ("ben", "typed-by-office-2"))], [401, 401, 200])

    def test_a_second_employee_of_the_same_name_gets_a_warning(self):
        ana = self.hire()
        again = {"last_name": "reyes", "first_name": "Ana", "position": "Guard", "monthly_salary": "15000", "username": "ana.2", "password": "typed-by-office-1"}
        r = self.post(self.officer, "employees", **again)
        self.assertEqual((r.status_code, "EMP-0001" in r.json()["detail"], Employee.objects.count()), (409, True, 1))
        self.prepare()
        self.officer.delete(f"{API}employees/{ana['id']}/")
        self.assertIn("not active", self.post(self.officer, "employees", **again).json()["detail"])
        self.assertEqual(self.post(self.officer, "employees", **again, anyway=True).status_code, 201)

    def test_removing_a_finance_officer_with_records_suspends_the_log_in(self):
        ben = self.hire("Cruz, Ben", client=self.mine, position="Finance officer", username="ben.cruz", password="typed-by-office-1")
        client = self.employee_client(ben, self.mine)
        self.prepare(client=client)  # its payroll keeps who made it
        self.assertTrue(self.mine.delete(f"{API}employees/{ben['id']}/").json()["kept"])
        [e] = self.mine.get(f"{API}employees/?removed=1").json()
        self.assertEqual((e["login_status"], client.get(f"{API}summary/").status_code in (401, 403)), ("Suspended", True))
        self.assertEqual(self.post(self.officer, f"employees/{ben['id']}/restore").status_code, 400)
        self.assertEqual(self.post(self.mine, f"employees/{ben['id']}/restore").status_code, 200)
        self.assertNotEqual(self.mine.get(f"{API}employees/").json()[0]["login_status"], "Suspended")

    def test_a_finance_officer_who_has_a_log_in_gets_a_salary(self):
        staff, theirs = (User.objects.get(email=e).pk for e in ("fin@shop.example", "fin@far.example"))
        add = lambda client, pk: self.post(client, "employees", name="Lim, Fe", position="Finance officer", monthly_salary="20000", staff_id=pk).status_code
        self.assertEqual([add(self.officer, staff), add(self.mine, theirs), add(self.mine, staff), add(self.mine, staff)], [400, 404, 201, 400])
        [e] = self.mine.get(f"{API}employees/").json()
        self.assertEqual((e["login_id"], e["login"], e["login_role"], User.objects.get(pk=staff).name), (staff, "fin@shop.example", "Finance officer", "Lim, Fe"))

    def test_one_school_never_reaches_another(self):
        ana = self.hire()
        p = self.prepare().json()
        slip = p["payslips"][0]
        self.assertEqual((self.theirs.get(f"{API}employees/").json(), self.theirs.get(f"{API}payrolls/").json()), ([], []))
        self.assertEqual(self.post(self.theirs, f"payrolls/{p['id']}/void").status_code, 404)
        for method, path in (("get", f"payrolls/{p['id']}"), ("delete", f"payrolls/{p['id']}"), ("patch", f"employees/{ana['id']}"),
                             ("delete", f"employees/{ana['id']}"), ("post", f"employees/{ana['id']}/login"), ("post", f"employees/{ana['id']}/restore"),
                             ("patch", f"payslips/{slip['id']}"), ("delete", f"payslips/{slip['id']}")):
            self.assertEqual(getattr(self.their_officer, method)(f"{API}{path}/", {}, format="json").status_code, 404, path)
        self.assertEqual(self.finalize(p, self.theirs).status_code, 404)
        self.assertEqual(APIClient().get(f"{API}payrolls/").status_code, 401)


class EmployeeRegistrationTests(PayrollTestCase):
    def setUp(self):
        super().setUp()
        School.objects.filter(pk__in=(self.shop.pk, self.other.pk)).update(employee_registration_open=True)

    def send(self, **data):
        return self.post(APIClient(), f"register-employee/{self.shop.slug}", **{
            "last_name": "Reyes", "first_name": "Ana", "position": "Teacher", "phone": "0917 123 4567", "address": "1 Rizal St, Pasig", "sss_no": "34-1234567-8",
            "username": "ana.reyes", "password": "chosen-by-ana-1", "consent": True, "consent_name": "Ana Reyes", **data})

    def approve(self, w, client=None, **changes):
        data = {k: w[k] for k in ("last_name", "first_name", "middle_name", "position", "phone", "email", "address", "sss_no", "philhealth_no", "pagibig_no", "tin")}
        return self.post(client or self.officer, f"employee-registrations/{w['id']}/approve", **{**data, "monthly_salary": "25000", **changes})

    def waiting(self, client=None):
        return (client or self.officer).get(f"{API}employee-registrations/").json()

    def test_a_registration_waits_until_the_office_adds_it_with_a_salary(self):
        sent = self.send(monthly_salary="999999")
        self.assertEqual(sent.status_code, 201, sent.content)
        [w] = self.waiting()
        self.assertEqual((w["number"], w["name"], w["on_file"], "monthly_salary" in w), (sent.json()["number"], "Reyes, Ana", "", False))
        self.assertEqual(self.approve(w, monthly_salary="").status_code, 400)
        self.assertEqual(self.approve(w).status_code, 201)
        e = Employee.objects.get()
        self.assertEqual((e.code, e.monthly_salary, e.sss_no, e.consent_name), ("EMP-0001", D("25000"), "34-1234567-8", "Ana Reyes"))
        self.assertEqual((self.waiting(), self.approve(w).status_code), ([], 400))
        self.assertEqual(self.send(username="ana.again").status_code, 201)
        self.assertEqual(self.waiting()[0]["on_file"], "EMP-0001")

    def test_the_three_name_parts_are_kept_as_typed(self):
        self.send(first_name="Ana Marie", middle_name="Dela Cruz")
        [w] = self.waiting()
        parts = ("Reyes, Ana Marie Dela Cruz", "Ana Marie", "Dela Cruz", "Reyes")
        keys = ("name", "first_name", "middle_name", "last_name")
        self.assertEqual(tuple(w[k] for k in keys), parts)
        added = self.approve(w).json()
        self.assertEqual(tuple(added[k] for k in keys), parts)
        edit = lambda **data: self.officer.patch(f"{API}employees/{added['id']}/", data, format="json")
        e = edit(last_name="Santos", first_name="Ana Marie", middle_name="").json()
        self.assertEqual(tuple(e[k] for k in keys), ("Santos, Ana Marie", "Ana Marie", "", "Santos"))
        self.assertEqual([edit(last_name="Santos").status_code, edit(last_name="", first_name="Ana").status_code], [400, 400])
        self.assertEqual(edit(phone="0917 000 1111").json()["name"], "Santos, Ana Marie")
        self.assertEqual(self.post(self.officer, "employees", position="Guard", monthly_salary="1").status_code, 400)

    def test_they_log_in_with_what_they_typed_on_the_form(self):
        self.send()
        [w] = self.waiting()
        self.assertEqual((w["username"], w["has_password"], "password" in w), ("ana.reyes", True, False))
        self.assertNotIn("chosen-by-ana-1", EmployeeRegistration.objects.get().password)
        log_in = lambda: APIClient().post("/api/v1/auth/login/", {"email": "ana.reyes", "password": "chosen-by-ana-1"}, format="json")
        self.assertEqual(log_in().status_code, 401)  # not before the school adds them
        self.assertEqual(self.approve(w, username="fin@far.example").status_code, 400)
        self.assertEqual(self.approve(w, username="ana.reyes").status_code, 201)
        self.assertEqual(log_in().json()["role"], "Employee")
        self.assertEqual(self.send().status_code, 400)  # taken now

    def test_two_registrations_cannot_wait_with_one_username(self):
        self.send()
        self.assertEqual([self.send(username=u).status_code for u in ("ANA.reyes", "", "ana.reyes2")], [400, 400, 201])

    def test_the_form_refuses_what_is_missing_or_wrong(self):
        for bad in ({"last_name": ""}, {"position": ""}, {"phone": "call me"}, {"sss_no": "123"}, {"consent": False}, {"consent_name": ""}, {"address": ""}, {"password": "short"}, {"password": ""}):
            self.assertEqual(self.send(**bad).status_code, 400, bad)
        self.assertEqual(self.send(website="http://spam.example").status_code, 201)  # a bot is not told
        self.assertEqual(self.waiting(), [])

    def test_the_form_is_always_open_until_the_account_stops(self):
        path = f"{API}employee-registrations/link/"
        School.objects.filter(pk=self.shop.pk).update(employee_registration_open=False)  # the old switch no longer counts
        self.assertIs(self.officer.get(path).json()["open"], True)
        self.assertEqual(self.mine.patch(path, {"open": False}, format="json").status_code, 405)
        self.assertEqual(self.send().status_code, 201)
        School.objects.filter(pk=self.shop.pk).update(status=School.Status.SUSPENDED)
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(APIClient().get(f"{API}register-employee/{self.shop.slug}/").json(), {"school": "Corner Shop", "open": False})

    def test_registrations_stay_in_their_school(self):
        self.send()
        [w] = self.waiting()
        self.assertEqual(self.waiting(self.theirs), [])
        self.assertEqual((self.approve(w, self.theirs).status_code, self.post(self.theirs, f"employee-registrations/{w['id']}/remove").status_code), (400, 400))
        self.assertEqual(self.post(self.officer, f"employee-registrations/{w['id']}/remove").status_code, 204)
        self.assertEqual(self.waiting(), [])
        sis = School.objects.create(name="Some School", employee_registration_open=True)
        self.assertEqual(APIClient().get(f"{API}register-employee/{sis.slug}/").status_code, 404)


class EmployeeUploadTests(PayrollTestCase):
    def upload(self, *rows, client=None):
        return self.post(client or self.officer, "employees/import", employees=[{"last_name": "Cruz", "first_name": "Ben", "position": "Teacher", "monthly_salary": "20000", **r} for r in rows])

    def test_it_adds_and_updates_and_keeps_what_an_empty_box_would_clear(self):
        self.assertEqual(self.upload({"phone": "0917 111 2222", "minimum_wage": True}).json(), {"added": 1, "updated": 0})
        self.assertEqual(self.upload({"monthly_salary": "22000", "phone": ""}, {"first_name": "Dina"}).json(), {"added": 1, "updated": 1})
        ben = Employee.objects.get(school=self.shop, name="Cruz, Ben")
        self.assertEqual((ben.monthly_salary, ben.phone, ben.minimum_wage), (22000, "0917 111 2222", True))
        self.assertIsNone(ben.user)

    def test_one_wrong_line_saves_nothing(self):
        r = self.upload({}, {"first_name": "Dina", "position": "finance officer"}, {})
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual([p["row"] for p in r.json()["problems"]], [1, 2])
        r = self.upload({}, {"first_name": "Dina", "monthly_salary": "0"})
        self.assertEqual([p["row"] for p in r.json()["problems"]], [1])
        self.assertFalse(Employee.objects.exists())

    def test_another_school_keeps_its_own_list(self):
        self.upload({}, client=self.their_officer)
        self.assertEqual(self.upload({}).json(), {"added": 1, "updated": 0})
        self.assertEqual(Employee.objects.filter(school=self.other).count(), 1)


class DeductionTests(PayrollTestCase):
    def add(self, employee, client=None, **data):
        return self.post(client or self.officer, "deductions", **{"employee": employee["id"], "name": "Insurance", "amount": "1000", **data})

    def slip(self, part="First half", month="2027-01-05", pay_date="2027-01-31"):
        r = self.prepare(part, month, pay_date=pay_date)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json(), r.json()["payslips"][0]

    def read(self, payroll):
        return self.officer.get(f"{API}payrolls/{payroll['id']}/").json()

    def test_a_deduction_is_taken_on_its_half_and_changes_drafts(self):
        ana = self.hire()
        payroll, before = self.slip()
        self.assertEqual(self.add(ana).status_code, 201)
        self.assertEqual(self.add(ana, name="Second only", schedule="Second half").status_code, 201)
        after = self.read(payroll)["payslips"][0]
        self.assertEqual([(d["name"], d["amount"]) for d in after["deductions"]], [("Insurance", "500.00")])
        self.assertEqual(D(before["net"]) - D(after["net"]), D("500"))

    def test_a_loan_stops_when_paid_and_voiding_gives_it_back(self):
        ana = self.hire()
        self.assertEqual(self.add(ana, name="Loan", total="700").status_code, 201)
        first, slip = self.slip()
        self.assertEqual((slip["deductions"][0]["amount"], slip["deductions"][0]["balance"]), ("500.00", "200.00"))
        self.assertEqual(self.finalize(first).status_code, 200)
        second, slip = self.slip("Second half")
        self.assertEqual((slip["deductions"][0]["amount"], slip["deductions"][0]["balance"]), ("200.00", "0.00"))
        self.assertEqual(self.finalize(second).status_code, 200)
        third, slip = self.slip(month="2027-02-05", pay_date="2027-02-15")
        self.assertEqual(slip["deductions"], [])
        self.assertEqual(self.post(self.mine, f"payrolls/{first['id']}/void").status_code, 200)
        self.assertEqual(self.read(third)["payslips"][0]["deductions"][0]["amount"], "500.00")

    def test_short_pay_takes_what_fits_and_keeps_the_rest_owed(self):
        ana = self.hire(salary="5000")
        self.assertEqual(self.add(ana, name="Big", amount="8000").status_code, 201)
        first, slip = self.slip()
        taken = D(slip["deductions"][0]["amount"])
        self.assertEqual(D(slip["net"]), 0)
        self.assertLess(taken, D("4000"))
        self.assertEqual(self.finalize(first).status_code, 200)
        self.assertEqual(D(self.officer.get(f"{API}deductions/").json()[0]["unpaid"]), D("4000") - taken)

    def test_government_amounts_are_typed_over_on_one_payslip(self):
        self.hire()
        payroll, slip = self.slip()
        changed = self.edit(slip, sss_override="100", tax_override="0").json()["payslips"][0]
        self.assertEqual((changed["sss"], changed["tax"]), ("100.00", "0.00"))
        back = self.edit(slip, sss_override=None).json()["payslips"][0]
        self.assertEqual((back["sss"], back["tax"]), (slip["sss"], "0.00"))

    def test_a_school_changes_its_rates_and_goes_back(self):
        self.hire()
        payroll, slip = self.slip()
        official = self.officer.get(f"{API}payroll-rates/").json()["official"]
        r = self.mine.put(f"{API}payroll-rates/", {**official, "sss_employee": "6"}, format="json")
        self.assertEqual((r.status_code, r.json()["custom"]), (200, True), r.content)
        self.assertGreater(D(self.read(payroll)["payslips"][0]["sss"]), D(slip["sss"]))
        self.assertFalse(self.their_officer.get(f"{API}payroll-rates/").json()["custom"])
        self.assertEqual(self.officer.put(f"{API}payroll-rates/", {**official, "sss_employee": "90"}, format="json").status_code, 400)
        self.assertFalse(self.officer.delete(f"{API}payroll-rates/").json()["custom"])
        self.assertEqual(self.read(payroll)["payslips"][0]["sss"], slip["sss"])

    def test_another_school_never_reads_or_changes_a_deduction(self):
        ana = self.hire()
        made = self.add(ana).json()
        self.assertEqual(self.their_officer.get(f"{API}deductions/").json(), [])
        self.assertEqual(self.add(ana, client=self.their_officer).status_code, 404)
        self.assertEqual(self.their_officer.patch(f"{API}deductions/{made['id']}/", {"amount": "1"}, format="json").status_code, 404)
        self.assertEqual(self.their_officer.delete(f"{API}deductions/{made['id']}/").status_code, 404)
        self.assertEqual(self.mine.delete(f"{API}deductions/{made['id']}/").status_code, 204)
