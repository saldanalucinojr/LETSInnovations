import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from cashier.tests import CashierTestCase, base

from . import services
from .models import SchoolFile

URL = "/api/v1/files/"
PDF = b"%PDF-1.4 hello"


def docx(*names):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return out.getvalue()


class FileTests(CashierTestCase):
    def client_for(self, email, role, school=None):
        client = APIClient()
        base.sign_in_as(client, base.make_user(email, school or self.school_a, role))
        client.get("/api/v1/auth/csrf/")
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        return client

    def upload(self, client, name="memo.pdf", data=PDF, category="Academic"):
        return client.post(URL, {"file": SimpleUploadedFile(name, data), "category": category}, format="multipart")

    def test_staff_share_files_and_download_them(self):
        registrar, teacher = self.client_for("r@a.example", "Registrar"), self.client_for("t@a.example", "Teacher")
        r = self.upload(registrar)
        self.assertEqual(r.status_code, 201, r.content)
        listed = teacher.get(URL).json()
        self.assertEqual([(f["name"], f["mine"], f["changeable"]) for f in listed["files"]], [("memo.pdf", False, False)])
        self.assertEqual(listed["used_bytes"], len(PDF))
        got = teacher.get(f"{URL}{r.json()['id']}/download/")
        self.assertEqual((got.status_code, got.content), (200, PDF))
        self.assertIn('attachment; filename="memo.pdf"', got["Content-Disposition"])
        self.assertEqual(got["X-Content-Type-Options"], "nosniff")

    def test_only_the_owner_or_the_admin_removes(self):
        registrar, cashier = self.client_for("r@a.example", "Registrar"), self.client_for("c@a.example", "Cashier")
        first, second = self.upload(registrar).json()["id"], self.upload(registrar).json()["id"]
        self.assertEqual(cashier.delete(f"{URL}{first}/").status_code, 403)
        self.assertEqual(registrar.delete(f"{URL}{first}/").status_code, 204)
        self.assertEqual(self.client_for("sa@a.example", "School admin").delete(f"{URL}{second}/").status_code, 204)
        self.assertFalse(SchoolFile.objects.exists())

    def test_each_role_opens_only_its_folders(self):
        admin = self.client_for("sa@a.example", "School admin")
        folders = ["Academic", "Student Records", "HR", "Accounting"]
        ids = {f: self.upload(admin, category=f).json()["id"] for f in folders}
        for role, allowed in {"School admin": folders, "Registrar": folders[:3], "Cashier": ["Academic", "HR", "Accounting"], "Teacher": folders[:1]}.items():
            client = self.client_for(f"x{role[:2]}@a.example".lower(), role)
            seen = client.get(URL).json()
            self.assertEqual({f["name"] for f in seen["folders"] if f["open"]}, set(allowed), role)
            self.assertEqual({f["category"] for f in seen["files"]}, set(allowed), role)
            for folder in folders:
                can = folder in allowed
                self.assertEqual(client.get(f"{URL}{ids[folder]}/download/").status_code, 200 if can else 404, (role, folder))
                self.assertEqual(self.upload(client, category=folder).status_code, 201 if can else 403, (role, folder))
                if not can:
                    self.assertEqual(client.delete(f"{URL}{ids[folder]}/").status_code, 404)
                    self.assertEqual(client.patch(f"{URL}{ids[folder]}/", {"category": "Academic"}, format="json").status_code, 404)

    def test_the_uploader_or_the_admin_moves_a_file_to_a_folder_they_can_open(self):
        registrar, cashier = self.client_for("r@a.example", "Registrar"), self.client_for("c@a.example", "Cashier")
        url = f"{URL}{self.upload(registrar).json()['id']}/"
        move = lambda client, folder: client.patch(url, {"category": folder}, format="json").status_code
        self.assertEqual((move(cashier, "HR"), move(registrar, "Accounting"), move(registrar, "Secret")), (403, 403, 400))
        self.assertEqual(move(registrar, "Student Records"), 200)
        self.assertEqual(cashier.get(URL).json()["files"], [])
        self.assertEqual(move(self.client_for("sa@a.example", "School admin"), "Accounting"), 200)
        self.assertEqual((move(registrar, "Academic"), registrar.delete(url).status_code), (404, 404))  # their own file, now in a folder they cannot open
        self.assertEqual(move(self.client_for("sa@b.example", "School admin", self.school_b), "HR"), 404)

    def test_files_from_before_the_folders_are_in_academic(self):
        teacher = self.client_for("t@a.example", "Teacher")
        url = f"{URL}{self.upload(teacher).json()['id']}/"
        SchoolFile.objects.update(category="Reports")
        self.assertEqual([f["category"] for f in teacher.get(URL).json()["files"]], ["Academic"])
        self.assertEqual(teacher.get(f"{url}download/").status_code, 200)

    def test_another_school_sees_and_touches_nothing(self):
        pk = self.upload(self.client_for("r@a.example", "Registrar")).json()["id"]
        other = self.client_for("sa@b.example", "School admin", self.school_b)
        self.assertEqual(other.get(URL).json()["files"], [])
        self.assertEqual(other.get(f"{URL}{pk}/download/").status_code, 404)
        self.assertEqual(other.delete(f"{URL}{pk}/").status_code, 404)
        self.assertTrue(SchoolFile.objects.filter(pk=pk).exists())

    def test_students_parents_and_guests_are_refused(self):
        for n, role in enumerate(("Student", "Parent")):
            client = self.client_for(f"n{n}@a.example", role)
            self.assertEqual(client.get(URL).status_code, 403, role)
            self.assertEqual(self.upload(client).status_code, 403, role)
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_bad_files_are_refused(self):
        client = self.client_for("r@a.example", "Registrar")
        bad = [("run.exe", b"MZ"), ("page.html", b"<html>"), ("fake.pdf", b"MZ"), ("empty.pdf", b""), ("noext", PDF),
               ("macro.docx", docx("word/vbaProject.bin")), ("broken.docx", b"PK\x03\x04junk"),
               ("big.pdf", b"%PDF" + b"0" * services.MAX_FILE_BYTES)]
        for name, data in bad:
            self.assertEqual(self.upload(client, name, data).status_code, 400, name)
        self.assertEqual(self.upload(client, category="Secret").status_code, 400)
        self.assertEqual(self.upload(client, "fine.docx", docx("word/document.xml")).status_code, 201)

    def test_a_full_school_takes_no_more(self):
        client = self.client_for("r@a.example", "Registrar")
        self.upload(client)
        SchoolFile.objects.update(size=services.MAX_SCHOOL_BYTES)
        self.assertEqual(self.upload(client).status_code, 400)
