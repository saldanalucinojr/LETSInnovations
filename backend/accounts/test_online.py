from datetime import timedelta

from django.utils import timezone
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
