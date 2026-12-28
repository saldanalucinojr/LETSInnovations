from datetime import timedelta

from django.utils import timezone

from cashier.models import Student
from rest_framework.test import APIClient

from .models import User
from .tests import ApiTestCase, make_user, sign_in_as


class OnlineStatusTests(ApiTestCase):
    def row(self, user):
        boss = APIClient()
        sign_in_as(boss, self.super_admin)
        return next(u for u in boss.get("/api/v1/users/").json() if u["id"] == user.pk)

    def test_a_request_shows_the_user_online_and_logging_out_shows_offline(self):
        user = make_user("till@a.example", self.school_a, "Cashier")
        self.assertFalse(self.row(user)["online"])
        client = APIClient()
        sign_in_as(client, user)
        client.get("/api/v1/auth/me/")
        self.assertTrue(self.row(user)["online"])
        client.get("/api/v1/auth/csrf/")
        client.post("/api/v1/auth/logout/", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        row = self.row(user)
        self.assertEqual((row["online"], row["last_active"] is not None), (False, True))

    def test_a_quiet_user_goes_offline(self):
        user = make_user("till@a.example", self.school_a, "Cashier")
        User.objects.filter(pk=user.pk).update(last_seen=timezone.now() - timedelta(minutes=5))
        self.assertFalse(self.row(user)["online"])


class SchoolPresenceTests(ApiTestCase):
    def test_registrar_and_school_admin_see_who_is_online_in_their_school_only(self):
        registrar = make_user("regi@a.example", self.school_a, "Registrar")
        teacher = make_user("teach@a.example", self.school_a, "Teacher")
        make_user("teach@b.example", self.school_b, "Teacher")
        login = make_user("stu@a.example", self.school_a, "Student")
        Student.objects.create(school=self.school_a, student_no="1", name="Ana", user=login)
        User.objects.filter(pk__in=[teacher.pk, login.pk]).update(last_seen=timezone.now())
        sign_in_as(self.client, registrar)
        staff = {r["id"]: r for r in self.client.get("/api/v1/portal/registrar/staff/").json()}
        self.assertEqual(set(staff), {registrar.pk, teacher.pk, self.admin_a.pk})
        self.assertEqual(set(staff[teacher.pk]), {"id", "name", "role", "online", "last_active"})
        self.assertTrue(staff[teacher.pk]["online"])
        self.assertTrue(self.client.get("/api/v1/portal/registrar/students/").json()[0]["online"])
        sign_in_as(self.client, self.admin_a)
        self.assertTrue(self.client.get("/api/v1/school/students/").json()[0]["online"])
