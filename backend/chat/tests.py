from rest_framework.test import APIClient

from cashier.tests import CashierTestCase, base

from .models import Message

URL = "/api/v1/chat/messages/"


class ChatTests(CashierTestCase):
    def client_for(self, user):
        client = APIClient()
        base.sign_in_as(client, user)
        client.get("/api/v1/auth/csrf/")
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        return client

    def test_staff_of_one_school_share_a_chat_no_other_school_sees(self):
        teacher = self.client_for(base.make_user("t@a.example", self.school_a, "Teacher"))
        registrar = self.client_for(base.make_user("r@a.example", self.school_a, "Registrar"))
        other = self.client_for(base.make_user("t@b.example", self.school_b, "Teacher"))
        r = teacher.post(URL, {"text": "  Meeting at 3  ", "school": self.school_b.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["text"], r.json()["author_role"], r.json()["mine"]), ("Meeting at 3", "Teacher", True))
        self.assertEqual(self.client_for(base.make_user("c@a.example", self.school_a, "Cashier")).get(URL).json()[0]["text"], "Meeting at 3")
        self.assertEqual(Message.objects.get().school_id, self.school_a.pk)
        seen = registrar.get(URL).json()
        self.assertEqual([(m["text"], m["mine"]) for m in seen], [("Meeting at 3", False)])
        self.assertEqual(self.admin_client(self.admin_a).get(URL).status_code, 200)
        self.assertEqual(other.get(URL).json(), [])
        self.assertEqual(teacher.post(URL, {"text": " "}, format="json").status_code, 400)
        self.assertEqual(teacher.post(URL, {"text": "x" * 501}, format="json").status_code, 400)

    def test_other_roles_are_refused(self):
        for n, role in enumerate(("Student", "Parent")):
            client = self.client_for(base.make_user(f"n{n}@a.example", self.school_a, role))
            self.assertEqual(client.get(URL).status_code, 403, role)
            self.assertEqual(client.post(URL, {"text": "hi"}, format="json").status_code, 403, role)
        self.assertEqual(APIClient().get(URL).status_code, 401)
