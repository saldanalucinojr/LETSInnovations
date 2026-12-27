from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from cashier.tests import CashierTestCase, base

URL = "/api/v1/logo/"
PNG = b"\x89PNG\r\n\x1a\n" + b"logo"


class LogoTests(CashierTestCase):
    def client_for(self, email, role, school=None):
        client = APIClient()
        base.sign_in_as(client, base.make_user(email, school or self.school_a, role))
        client.get("/api/v1/auth/csrf/")
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        return client

    def upload(self, client, data=PNG, name="logo.png"):
        return client.post(URL, {"file": SimpleUploadedFile(name, data)}, format="multipart")

    def test_admin_sets_the_logo_and_the_school_sees_it(self):
        admin, student = self.client_for("ad@a.example", "School admin"), self.client_for("s@a.example", "Student")
        self.assertEqual(student.get(URL).status_code, 204)
        self.assertEqual(self.upload(admin).status_code, 204)
        r = student.get(URL)
        self.assertEqual((r.status_code, r["Content-Type"], r.content), (200, "image/png", PNG))

    def test_only_the_admin_changes_it(self):
        for n, role in enumerate(["Registrar", "Cashier", "Teacher", "Student", "Parent"]):
            self.assertEqual(self.upload(self.client_for(f"u{n}@a.example", role)).status_code, 403, role)

    def test_another_school_never_sees_it(self):
        self.upload(self.client_for("ad@a.example", "School admin"))
        self.assertEqual(self.client_for("ad@b.example", "School admin", self.school_b).get(URL).status_code, 204)

    def test_only_small_png_or_jpg_is_accepted(self):
        admin = self.client_for("ad@a.example", "School admin")
        self.assertEqual(self.upload(admin, b"<svg onload=alert(1)>", "logo.png").status_code, 400)
        self.assertEqual(self.upload(admin, PNG + b"0" * (1024 * 1024)).status_code, 400)
