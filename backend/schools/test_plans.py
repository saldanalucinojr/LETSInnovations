from accounts.tests import ApiTestCase, sign_in_as
from schools.models import PlanPrice, School


class PlanPriceTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        sign_in_as(self.client, self.super_admin)

    def url(self, product, plan):
        return f"/api/v1/plans/{PlanPrice.objects.get(product=product, plan=plan).pk}/"

    def test_the_four_plans_are_there(self):
        rows = self.client.get("/api/v1/plans/").json()
        self.assertEqual([(r["product"], r["plan"], r["price"], r["period"], r["setup_fee"], r["recommended"]) for r in rows], [
            ("Accounting", "Starter", "1500.00", "month", "0.00", False), ("Accounting", "Standard", "2500.00", "month", "14000.00", True),
            ("SIS", "Basic", "25000.00", "year", "0.00", False), ("SIS", "Standard", "35000.00", "year", "0.00", True)])

    def test_super_admin_edits_a_plan_and_one_per_product_is_recommended(self):
        r = self.client.patch(self.url("Accounting", "Starter"), {"price": "1600", "features": ["One"], "recommended": True, "plan": "Basic", "product": "SIS"}, format="json")
        self.assertEqual((r.status_code, r.json()["price"], r.json()["features"], r.json()["plan"], r.json()["product"]), (200, "1600.00", ["One"], "Starter", "Accounting"))
        self.assertEqual(list(PlanPrice.objects.filter(recommended=True).values_list("product", "plan")), [("Accounting", "Starter"), ("SIS", "Standard")])
        for bad in ({"price": "0"}, {"price": "x"}, {"setup_fee": "-1"}, {"features": []}, {"features": [""]}, {"title": ""}, {"period": "week"}):
            self.assertEqual(self.client.patch(self.url("SIS", "Basic"), bad, format="json").status_code, 400, bad)
        self.assertEqual(self.client.patch("/api/v1/plans/999999/", {"price": "5"}, format="json").status_code, 404)

    def test_nobody_else_sees_or_edits_plans(self):
        sign_in_as(self.client, self.admin_a)
        self.assertEqual(self.client.get("/api/v1/plans/").status_code, 403)
        self.assertEqual(self.client.patch(self.url("SIS", "Basic"), {"price": "1"}, format="json").status_code, 403)

    def test_a_school_gets_only_a_plan_of_its_own_product(self):
        shop = School.objects.create(name="Shop", product="Accounting", plan="Trial")
        for school, plan, status in ((self.school_a, "Basic", 200), (self.school_a, "Starter", 400), (shop, "Basic", 400), (shop, "Starter", 200)):
            self.assertEqual(self.client.patch(f"/api/v1/schools/{school.pk}/", {"plan": plan}, format="json").status_code, status, (school.name, plan))
        shop.refresh_from_db()
        self.assertFalse(shop.limited)  # Starter is paid, so nothing is locked
        self.assertEqual(self.client.post("/api/v1/schools/", {"name": "N", "plan": "Starter", "email": "n@n.example"}, format="json").status_code, 400)
