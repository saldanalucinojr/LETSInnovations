from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import URLPattern, get_resolver
from django.utils import timezone
from rest_framework.settings import api_settings
from rest_framework.test import APIClient, APITestCase

from accounts import services
from accounts.models import AuditEvent, EmailCode, SignupRequest, User
from accounts.roles import PRODUCT_ROLES, ROLE_NAMES
from accounts.serializers import is_ph_landline
from schools.models import School

PASSWORD = "correct-horse-battery-9"
EMERGENCY = {"emergency_name": "Rosa Cruz", "emergency_relationship": "Mother", "emergency_phone": "0917 123 4567",
             "birth_date": "1990-05-01", "sex": "Female", "civil_status": "Single", "address": "9 Pine St", "barangay": "Lahug", "city": "Cebu City", "province": "Cebu"}  # a new employee must have these


def make_school(name, status=School.Status.ACTIVE):
    return School.objects.create(name=name, status=status)


def make_user(email, school=None, role=None, superuser=False, status=User.Status.ACTIVE, password=PASSWORD):
    if superuser:
        return User.objects.create_superuser(email, password, name=email.split("@")[0])
    user = User.objects.create_user(email, password, name=email.split("@")[0], school=school, status=status)
    user.groups.set([Group.objects.get(name=role or ROLE_NAMES[0])])
    return user


def sign_in_as(client, user):
    """Put real tokens in the client's cookies, as the browser would hold after a login."""
    access, refresh = services.issue_tokens(user)
    client.cookies["lets_access"] = access
    client.cookies["lets_refresh"] = refresh


def sign_up(client, body):
    """Both steps of the form: ask for the code, then send it with the same details. Anything else answers at once."""
    r = client.post("/api/v1/auth/signup/", body, format="json")
    if r.status_code != 202:
        return r
    code = mail.outbox[-1].subject.split()[-1]
    return client.post("/api/v1/auth/signup/", {**body, "email_code": code}, format="json")


class ApiTestCase(APITestCase):
    def setUp(self):
        cache.clear()  # the login throttle lives in the cache
        self.school_a = make_school("School A")
        self.school_b = make_school("School B")
        self.super_admin = make_user("root@letsolution.example", superuser=True)
        self.admin_a = make_user("admin@a.example", self.school_a, "School admin")
        self.client = APIClient()


class LoginTests(ApiTestCase):
    url = "/api/v1/auth/login/"

    def test_super_admin_logs_in_with_httponly_cookies_and_no_tokens_in_body(self):
        r = self.client.post(self.url, {"email": "ROOT@letsolution.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["is_super_admin"])
        self.assertNotIn("access", r.json())
        self.assertNotIn("refresh", r.json())
        for name in ("lets_access", "lets_refresh"):
            self.assertTrue(r.cookies[name]["httponly"])
            self.assertEqual(r.cookies[name]["samesite"], "Lax")

    def test_wrong_password_is_401_without_cookies(self):
        r = self.client.post(self.url, {"email": "root@letsolution.example", "password": "nope"}, format="json")
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("lets_access", r.cookies)

    def test_unknown_email_looks_the_same_as_wrong_password(self):
        r = self.client.post(self.url, {"email": "ghost@x.example", "password": "nope"}, format="json")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["detail"], "Email, username or password is wrong.")

    def test_user_with_no_role_and_correct_password_is_refused_with_no_session(self):
        User.objects.create_user("reg@a.example", PASSWORD, name="Reg", school=self.school_a, status=User.Status.ACTIVE)
        r = self.client.post(self.url, {"email": "reg@a.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("cannot open a dashboard", r.json()["detail"])
        self.assertNotIn("lets_access", r.cookies)

    def test_user_at_suspended_school_cannot_log_in(self):
        self.school_a.status = School.Status.SUSPENDED
        self.school_a.save()
        r = self.client.post(self.url, {"email": "admin@a.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_login_is_rate_limited_and_a_forged_forwarded_header_does_not_help(self):
        body = {"email": "root@letsolution.example", "password": "bad"}
        for i in range(20):
            self.client.post(self.url, body, format="json", HTTP_X_FORWARDED_FOR=f"9.9.9.{i}")
        r = self.client.post(self.url, body, format="json", HTTP_X_FORWARDED_FOR="8.8.8.8")
        self.assertEqual(r.status_code, 429)

    def test_the_limits_count_the_visitor_the_edge_names(self):
        body = {"email": "root@letsolution.example", "password": "bad"}
        ask = lambda visitor, **more: self.client.post(self.url, body, format="json", HTTP_CF_CONNECTING_IP=visitor, **more).status_code
        for proxies in (0, 2):
            cache.clear()
            with override_settings(CLIENT_IP_HEADER="CF-Connecting-IP"), patch.object(api_settings, "NUM_PROXIES", proxies, create=True):
                self.client = APIClient()
                codes = [ask("203.0.113.5", HTTP_X_FORWARDED_FOR=f"9.9.9.{i}, 10.0.0.{i}", REMOTE_ADDR=f"10.0.0.{i}") for i in range(11)]
                self.assertEqual((codes[9], codes[10], ask("203.0.113.6")), (401, 429, 401))
        cache.clear()
        self.client = APIClient()  # not set: a caller may write the header, so it counts for nothing
        self.assertEqual([ask(f"203.0.113.{i}") for i in range(11)][-1], 429)

    def test_a_school_office_can_log_in_several_people_in_a_minute(self):
        for _ in range(8):
            r = self.client.post(self.url, {"email": "admin@a.example", "password": PASSWORD}, format="json")
            self.assertEqual(r.status_code, 200)

    def test_csrf_is_enforced_on_login(self):
        strict = APIClient(enforce_csrf_checks=True)
        r = strict.post(self.url, {"email": "root@letsolution.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 403)


class SessionTests(ApiTestCase):
    def test_refresh_rotates_and_old_refresh_token_stops_working(self):
        sign_in_as(self.client, self.super_admin)
        old = self.client.cookies["lets_refresh"].value
        r = self.client.post("/api/v1/auth/refresh/")
        self.assertEqual(r.status_code, 204)
        new = r.cookies["lets_refresh"].value
        self.assertNotEqual(old, new)
        replay = APIClient()
        replay.cookies["lets_refresh"] = old
        self.assertEqual(replay.post("/api/v1/auth/refresh/").status_code, 401)

    def test_logout_revokes_the_refresh_token_and_clears_cookies(self):
        sign_in_as(self.client, self.super_admin)
        refresh = self.client.cookies["lets_refresh"].value
        r = self.client.post("/api/v1/auth/logout/")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.cookies["lets_access"].value, "")
        replay = APIClient()
        replay.cookies["lets_refresh"] = refresh
        self.assertEqual(replay.post("/api/v1/auth/refresh/").status_code, 401)

    def test_user_without_a_dashboard_cannot_refresh_into_a_session(self):
        sign_in_as(self.client, User.objects.create_user("reg@a.example", PASSWORD, name="Reg", school=self.school_a, status=User.Status.ACTIVE))
        self.assertEqual(self.client.post("/api/v1/auth/refresh/").status_code, 401)

    def test_authenticated_writes_need_a_csrf_token(self):
        strict = APIClient(enforce_csrf_checks=True)
        sign_in_as(strict, self.super_admin)
        r = strict.post("/api/v1/schools/", {"name": "Z", "plan": "Trial", "email": "z@z.example"}, format="json")
        self.assertEqual(r.status_code, 403)


class AccessControlTests(ApiTestCase):
    endpoints = ["/api/v1/users/", "/api/v1/schools/", "/api/v1/activity/", "/api/v1/schema/"]

    def test_anonymous_is_rejected_everywhere(self):
        for url in self.endpoints:
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_school_admin_token_is_rejected_everywhere(self):
        sign_in_as(self.client, self.admin_a)
        for url in self.endpoints:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_membership_in_a_group_never_grants_dashboard_access(self):
        user = make_user("sneaky@a.example", self.school_a, "School admin")
        user.groups.add(*Group.objects.all())
        sign_in_as(self.client, user)
        self.assertEqual(self.client.get("/api/v1/users/").status_code, 403)

    def test_super_admin_is_allowed(self):
        sign_in_as(self.client, self.super_admin)
        for url in self.endpoints:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_roles_come_from_the_database(self):
        self.assertEqual(sorted(Group.objects.values_list("name", flat=True)), sorted(sum(PRODUCT_ROLES.values(), [])))


class DashboardApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user_b = make_user("cash@b.example", self.school_b, "Cashier")
        sign_in_as(self.client, self.super_admin)

    def test_listing_is_scoped_by_school_and_never_returns_super_admins(self):
        everyone = self.client.get("/api/v1/users/").json()
        self.assertEqual({u["email"] for u in everyone}, {"admin@a.example", "cash@b.example"})
        only_a = self.client.get(f"/api/v1/users/?school={self.school_a.pk}").json()
        self.assertEqual([u["email"] for u in only_a], ["admin@a.example"])
        self.assertEqual(only_a[0]["role"], "School admin")

    def test_super_admin_account_cannot_be_edited_or_deleted_through_the_users_api(self):
        url = f"/api/v1/users/{self.super_admin.pk}/"
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"status": "Suspended"}, format="json").status_code, 404)

    def test_create_user_is_invited_with_role_and_logged(self):
        payload = {"name": "New Person", "email": "New@A.example", "school": self.school_a.pk, "role": "School admin", "password": "Typed-By-Admin-1"}
        r = self.client.post("/api/v1/users/", payload, format="json")
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertEqual((body["status"], body["role"], body["email"]), ("Invited", "School admin", "new@a.example"))
        user = User.objects.get(pk=body["id"])
        self.assertTrue(user.check_password("Typed-By-Admin-1"))
        self.assertFalse([k for k in body if "password" in k])
        self.assertEqual(self.client.get("/api/v1/activity/").json()[0]["text"], "New Person was added to School A as School admin")

    def test_school_admin_can_be_created_with_a_username(self):
        base = {"name": "Pat", "school": self.school_a.pk, "role": "School admin", "password": "Typed-By-Admin-1"}
        r = self.client.post("/api/v1/users/", {**base, "email": "Pat.Admin"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["email"], "pat.admin")
        fresh = APIClient()
        login = fresh.post("/api/v1/auth/login/", {"email": "PAT.admin", "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual(login.status_code, 200)
        self.assertEqual(fresh.get("/api/v1/school/").status_code, 200)  # nothing to change first
        self.assertIn("email", self.client.post("/api/v1/users/", {**base, "email": "a b"}, format="json").json())

    def test_super_admin_types_the_new_password_and_it_ends_sessions(self):
        victim = self.admin_a
        client = APIClient()
        client.post("/api/v1/auth/login/", {"email": victim.email, "password": PASSWORD}, format="json")
        refresh_cookie = client.cookies["lets_refresh"].value
        temp = "Typed-By-Admin-1"
        answers = [self.client.post(f"/api/v1/users/{victim.pk}/password/", {"password": p}, format="json").status_code for p in ("", "short", "12345678901", temp)]
        self.assertEqual(answers, [400, 400, 400, 204])
        other = APIClient()
        self.assertEqual(other.post("/api/v1/auth/login/", {"email": victim.email, "password": PASSWORD}, format="json").status_code, 401)
        login = other.post("/api/v1/auth/login/", {"email": victim.email, "password": temp}, format="json")
        self.assertEqual((login.status_code, other.get("/api/v1/school/").status_code), (200, 200))
        client.cookies["lets_refresh"] = refresh_cookie
        self.assertEqual(client.post("/api/v1/auth/refresh/").status_code, 401)

    def test_password_reset_is_super_admin_only_and_never_for_super_admins(self):
        self.assertEqual(self.client.post(f"/api/v1/users/{self.super_admin.pk}/password/", {"password": "Typed-By-Admin-1"}, format="json").status_code, 404)
        sign_in_as(self.client, self.admin_a)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.user_b.pk}/password/", {"password": "Typed-By-Admin-1"}, format="json").status_code, 403)

    def test_super_admin_can_only_create_school_admins(self):
        r = self.client.post("/api/v1/users/", {"name": "X", "email": "x@a.example", "school": self.school_a.pk, "role": "Cashier", "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("role", r.json())

    def test_create_user_rejects_duplicate_email_unknown_role_and_unknown_school(self):
        base = {"name": "X", "email": "x@a.example", "school": self.school_a.pk, "role": "School admin", "password": "Typed-By-Admin-1"}
        dup = self.client.post("/api/v1/users/", {**base, "email": "ADMIN@a.example"}, format="json")
        self.assertEqual(dup.status_code, 400)
        self.assertIn("email", dup.json())
        self.assertIn("role", self.client.post("/api/v1/users/", {**base, "role": "Wizard"}, format="json").json())
        self.assertIn("school", self.client.post("/api/v1/users/", {**base, "school": 9999}, format="json").json())

    def test_edit_moves_a_user_to_another_school_and_changes_role(self):
        r = self.client.patch(f"/api/v1/users/{self.user_b.pk}/", {"school": self.school_a.pk, "role": "Registrar"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["school"], r.json()["role"]), (self.school_a.pk, "Registrar"))

    def test_edit_may_keep_own_email_but_not_take_anothers(self):
        url = f"/api/v1/users/{self.user_b.pk}/"
        self.assertEqual(self.client.patch(url, {"email": "cash@b.example"}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"email": "admin@a.example"}, format="json").status_code, 400)

    def test_suspend_then_reactivate_returns_invited_user_to_invited(self):
        url = f"/api/v1/users/{self.user_b.pk}/"
        self.assertEqual(self.client.patch(url, {"status": "Suspended"}, format="json").json()["status"], "Suspended")
        self.assertEqual(self.client.patch(url, {"status": "Active"}, format="json").json()["status"], "Invited")

    def test_delete_user(self):
        self.assertEqual(self.client.delete(f"/api/v1/users/{self.user_b.pk}/").status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.user_b.pk).exists())

    def test_create_school_makes_no_login_and_the_admin_is_added_after(self):
        before = User.objects.count()
        r = self.client.post("/api/v1/schools/", {"name": "School C", "plan": "Trial", "email": "Office@C.example"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()["name"], r.json()["email"]), ("School C", "office@c.example"))
        self.assertEqual(User.objects.count(), before)
        self.assertEqual(self.client.post("/api/v1/schools/", {"name": "School D", "plan": "Trial"}, format="json").status_code, 400)
        made = self.client.post("/api/v1/users/", {"name": "Boss", "email": "boss", "password": "Typed-By-Admin-1", "school": r.json()["id"], "role": "School admin"}, format="json")
        self.assertEqual((made.status_code, made.json()["school"]), (201, r.json()["id"]))

    def test_super_admin_can_change_a_schools_plan_and_it_is_logged(self):
        url = f"/api/v1/schools/{self.school_a.pk}/"
        self.assertEqual(self.school_a.plan, "Trial")
        r = self.client.patch(url, {"plan": "Standard"}, format="json")
        self.assertEqual((r.status_code, r.json()["plan"], r.json()["status"]), (200, "Standard", "Active"))
        self.school_a.refresh_from_db()
        self.assertEqual(self.school_a.plan, "Standard")
        self.assertTrue(AuditEvent.objects.filter(school=self.school_a, text__contains="Trial plan to the Standard").exists())
        self.assertEqual(self.client.patch(url, {"plan": "Gold"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {}, format="json").status_code, 400)

    def test_school_name_is_unique_ignoring_case(self):
        r = self.client.post("/api/v1/schools/", {"name": "school a", "plan": "Trial", "email": "q@q.example"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_suspending_a_school_blocks_its_users_and_reactivating_restores_them(self):
        url = f"/api/v1/schools/{self.school_a.pk}/"
        self.assertEqual(self.client.patch(url, {"status": "Suspended"}, format="json").json()["status"], "Suspended")
        self.assertFalse(User.objects.get(pk=self.admin_a.pk).is_active)
        self.assertTrue(User.objects.get(pk=self.user_b.pk).is_active)
        self.client.patch(url, {"status": "Active"}, format="json")
        self.assertTrue(User.objects.get(pk=self.admin_a.pk).is_active)


class SchoolAdminLoginTests(ApiTestCase):
    def test_school_admin_logs_in_and_first_login_accepts_the_invitation(self):
        invited = make_user("new@a.example", self.school_a, "School admin", status=User.Status.INVITED)
        r = self.client.post("/api/v1/auth/login/", {"email": "new@a.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["role"], r.json()["school"], r.json()["is_super_admin"]), ("School admin", self.school_a.pk, False))
        invited.refresh_from_db()
        self.assertEqual(invited.status, User.Status.ACTIVE)


class SchoolAdminApiTests(ApiTestCase):
    """School A's admin must never see or change anything that belongs to School B."""

    def setUp(self):
        super().setUp()
        self.cash_a = make_user("cash@a.example", self.school_a, "Cashier")
        self.admin_b = make_user("admin@b.example", self.school_b, "School admin")
        self.cash_b = make_user("cash@b.example", self.school_b, "Cashier")
        sign_in_as(self.client, self.admin_a)

    def test_lists_only_own_school(self):
        self.assertEqual(self.client.get("/api/v1/school/").json()["name"], "School A")
        emails = {u["email"] for u in self.client.get("/api/v1/school/users/").json()}
        self.assertEqual(emails, {"admin@a.example", "cash@a.example"})

    def test_other_schools_user_is_404_for_read_edit_and_delete(self):
        url = f"/api/v1/school/users/{self.cash_b.pk}/"
        self.assertEqual(self.client.patch(url, {"name": "Hacked"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.cash_b.refresh_from_db()
        self.assertNotEqual(self.cash_b.name, "Hacked")

    def test_school_admin_cannot_create_school_admins(self):
        r = self.client.post("/api/v1/school/users/", {"name": "X", "email": "x@a.example", "role": "School admin"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("role", r.json())

    def test_created_user_always_lands_in_own_school_even_if_a_school_is_sent(self):
        r = self.client.post(
            "/api/v1/school/users/",
            {"name": "New", "email": "n@a.example", "role": "Registrar", "school": self.school_b.pk, "employee": EMERGENCY, "password": "Typed-By-Admin-1"},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["school"], self.school_a.pk)

    def test_cannot_move_a_user_to_another_school(self):
        r = self.client.patch(f"/api/v1/school/users/{self.cash_a.pk}/", {"school": self.school_b.pk}, format="json")
        self.assertEqual(r.status_code, 200)
        self.cash_a.refresh_from_db()
        self.assertEqual(self.cash_a.school_id, self.school_a.pk)

    def test_cannot_touch_own_role_status_or_account(self):
        url = f"/api/v1/school/users/{self.admin_a.pk}/"
        self.assertEqual(self.client.patch(url, {"status": "Suspended"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"role": "Cashier"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(self.client.patch(url, {"name": "Renamed"}, format="json").status_code, 200)

    def test_edit_suspend_and_delete_own_school_user(self):
        url = f"/api/v1/school/users/{self.cash_a.pk}/"
        r = self.client.patch(url, {"role": "Registrar", "status": "Suspended"}, format="json")
        self.assertEqual((r.json()["role"], r.json()["status"]), ("Registrar", "Suspended"))
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_duplicate_email_across_schools_is_refused(self):
        r = self.client.post("/api/v1/school/users/", {"name": "X", "email": "CASH@b.example", "role": "Cashier", "employee": EMERGENCY, "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_activity_shows_only_own_school_events(self):
        from accounts.services import record_event

        record_event(self.super_admin, "A thing happened at A", self.school_a)
        record_event(self.super_admin, "A thing happened at B", self.school_b)
        texts = [e["text"] for e in self.client.get("/api/v1/school/activity/").json()]
        self.assertIn("A thing happened at A", texts)
        self.assertNotIn("A thing happened at B", texts)

    def test_school_admin_cannot_use_super_admin_api(self):
        for url in ("/api/v1/users/", "/api/v1/schools/", "/api/v1/activity/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_other_roles_and_super_admin_cannot_use_school_api(self):
        for user in (self.cash_a, self.super_admin):
            client = APIClient()
            sign_in_as(client, user)
            for url in ("/api/v1/school/", "/api/v1/school/users/", "/api/v1/school/activity/"):
                self.assertEqual(client.get(url).status_code, 403, (user.email, url))

    def test_anonymous_is_rejected(self):
        for url in ("/api/v1/school/", "/api/v1/school/users/", "/api/v1/school/activity/"):
            self.assertEqual(APIClient().get(url).status_code, 401, url)

    def test_suspended_school_locks_its_admin_out_of_the_api(self):
        self.school_a.status = School.Status.SUSPENDED
        self.school_a.save()
        self.assertEqual(self.client.get("/api/v1/school/users/").status_code, 401)


class ChosenLoginTests(ApiTestCase):
    """People pick their own username and password, or an admin types them. Nobody is made to change one."""

    def change(self, client, current, new):
        return client.post("/api/v1/auth/password/change/", {"current_password": current, "password": new}, format="json")

    def test_someone_may_change_their_password_but_only_with_the_current_one(self):
        me = APIClient()
        sign_in_as(me, self.admin_a)
        for current, new in (("wrong", "My-Own-Pass-77"), ("", "My-Own-Pass-77"), (PASSWORD, "short-1"), (PASSWORD, "password123"), (PASSWORD, PASSWORD), (PASSWORD, self.admin_a.email)):
            self.assertEqual(self.change(me, current, new).status_code, 400, (current, new))
        self.assertEqual(self.change(me, PASSWORD, "pine-77x").status_code, 200)  # 8 characters are enough
        self.assertEqual(me.get("/api/v1/school/").status_code, 200)
        log_in = lambda pw: APIClient().post("/api/v1/auth/login/", {"email": self.admin_a.email, "password": pw}, format="json").status_code
        self.assertEqual([log_in(PASSWORD), log_in("pine-77x")], [401, 200])
        self.assertEqual(self.change(APIClient(), "pine-77x", "My-Own-Pass-77").status_code, 401)

    def test_an_account_from_before_is_no_longer_stopped(self):
        User.objects.filter(pk=self.admin_a.pk).update(must_change_password=True)
        me = APIClient()
        self.assertEqual(me.post("/api/v1/auth/login/", {"email": self.admin_a.email, "password": PASSWORD}, format="json").status_code, 200)
        self.assertEqual(me.get("/api/v1/school/").status_code, 200)

    def test_an_admin_cannot_leave_out_the_password_or_use_the_username_as_one(self):
        sign_in_as(self.client, self.admin_a)
        body = {"first_name": "Lina", "last_name": "Cruz", "email": "lina.cruz7", "role": "Teacher", "employee": EMERGENCY}
        for bad in ({}, {"password": ""}, {"password": "short"}, {"password": "lina.cruz7"}):
            r = self.client.post("/api/v1/school/users/", {**body, **bad}, format="json")
            self.assertEqual((r.status_code, list(r.json())), (400, ["password"]), bad)

    def test_a_username_is_held_by_someone_still_waiting_at_another_school(self):
        School.objects.filter(pk=self.school_b.pk).update(teacher_registration_open=True)
        sent = APIClient().post(f"/api/v1/register-teacher/{self.school_b.slug}/", {"first_name": "Lina", "last_name": "Cruz", "email": "lina", "password": "chosen-by-lina-1", "consent": True,
                                "employee": {**EMERGENCY, "birth_date": "1990-05-01"}}, format="json")
        self.assertEqual(sent.status_code, 201, sent.content)
        sign_in_as(self.client, self.admin_a)
        r = self.client.post("/api/v1/school/users/", {"first_name": "L", "last_name": "C", "email": "LINA", "role": "Teacher", "employee": EMERGENCY, "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual((r.status_code, list(r.json())), (400, ["email"]))


class StaffNamePartsTests(ApiTestCase):
    url = "/api/v1/school/users/"
    body = {"first_name": "Maria", "middle_name": "dizon", "last_name": "Santos", "contact_number": "+63 912 345 6789", "email": "maria@a.example", "role": "Teacher", "employee": EMERGENCY, "password": "Typed-By-Admin-1"}

    def test_staff_are_stored_with_name_parts_and_contact_number(self):
        sign_in_as(self.client, self.admin_a)
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        user = User.objects.get(email="maria@a.example")
        self.assertEqual((user.name, user.first_name, user.last_name, user.contact_number), ("Santos, Maria dizon", "Maria", "Santos", "+63 912 345 6789"))
        r = self.client.patch(f"{self.url}{user.pk}/", {"first_name": "Mia", "middle_name": "", "last_name": "Santos"}, format="json")
        self.assertEqual((r.status_code, r.json()["name"], r.json()["contact_number"]), (200, "Santos, Mia", "+63 912 345 6789"))

    def test_bad_staff_names_and_numbers_are_refused(self):
        sign_in_as(self.client, self.admin_a)
        r = self.client.post(self.url, {"email": "x@a.example", "role": "Teacher"}, format="json").json()
        self.assertEqual(sorted(r), ["first_name", "last_name"])
        r = self.client.post(self.url, {**self.body, "contact_number": "call me"}, format="json").json()
        self.assertIn("contact_number", r)


class AddSchoolWithAdminTests(ApiTestCase):
    url = "/api/v1/schools/"
    body = {"name": "Lakeside School", "plan": "Trial", "email": "office@lakeside.example", "phone": "+63 912 345 6789",
            "first_name": "Pat", "middle_name": "Cruz", "last_name": "Lim", "login": "pat@lakeside.example", "password": "Tr1cky-Bridge-77"}

    def test_the_school_and_its_admin_are_made_together(self):
        sign_in_as(self.client, self.super_admin)
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        user = User.objects.get(email="pat@lakeside.example")
        self.assertEqual((user.name, user.role, user.school.phone), ("Lim, Pat Cruz", "School admin", "+63 912 345 6789"))
        self.assertTrue(user.check_password(self.body["password"]))

    def test_a_bad_admin_leaves_no_school(self):
        sign_in_as(self.client, self.super_admin)
        r = self.client.post(self.url, {**self.body, "password": "short"}, format="json")
        self.assertIn("password", r.json())
        r = self.client.post(self.url, {**self.body, "last_name": ""}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(School.objects.filter(name="Lakeside School").exists())


class SignupTests(ApiTestCase):
    signup = "/api/v1/auth/signup/"
    body = {"first_name": "Pat", "middle_name": "cruz", "last_name": "Lim", "school_name": "Lakeside School", "school_email": "Office@Lakeside.example", "school_phone": "(02) 8123 4567", "school_tin": "123-456-789-000", "school_address": "12 Mabini St.", "school_barangay": "Lahug", "school_city": "Cebu City", "school_province": "Cebu", "email": "pat@lakeside.example", "password": "Tr1cky-Bridge-77"}

    def ask(self, **change):
        return sign_up(self.client, {**self.body, **change})

    def test_application_is_stored_apart_from_users_and_cannot_log_in(self):
        users = User.objects.count()
        self.assertEqual(self.ask().status_code, 201)
        self.assertEqual(User.objects.count(), users)
        stored = SignupRequest.objects.get()
        self.assertNotEqual(stored.password, self.body["password"])
        self.assertEqual(stored.school_email, "office@lakeside.example")
        self.assertEqual((stored.name, stored.first_name, stored.middle_name, stored.last_name), ("Lim, Pat cruz", "Pat", "cruz", "Lim"))
        r = self.client.post("/api/v1/auth/login/", {"email": self.body["email"], "password": self.body["password"]}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("waiting", r.json()["detail"])
        wrong = self.client.post("/api/v1/auth/login/", {"email": self.body["email"], "password": "not-it-at-all"}, format="json")
        self.assertEqual(wrong.status_code, 401)

    def test_many_schools_may_sign_up_from_one_connection_until_the_daily_cap(self):
        send = lambda n: self.ask(email=f"head{n}@lakeside.example", school_name=f"Lakeside {n}", school_email=f"office{n}@lakeside.example")
        self.assertEqual([send(n).status_code for n in range(12)], [201] * 12)
        with patch("accounts.services.MAX_SIGNUPS_A_DAY", 12):
            self.assertEqual(send(12).status_code, 409)
            SignupRequest.objects.update(created_at=timezone.now() - timedelta(days=2))
            School.objects.update(created_at=timezone.now() - timedelta(days=2))
            self.assertEqual(send(12).status_code, 201)

    def send(self, **change):
        return self.client.post(self.signup, {**self.body, **change}, format="json")

    def test_nothing_is_made_until_the_code_from_the_school_email_is_typed(self):
        self.assertEqual(self.send().status_code, 202)
        self.assertEqual(mail.outbox[-1].to, ["office@lakeside.example"])
        code = mail.outbox[-1].subject.split()[-1]
        self.assertFalse(SignupRequest.objects.exists())
        self.assertNotEqual(EmailCode.objects.get().code, code)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(self.send(email_code=wrong).status_code, 400)
        self.assertEqual(EmailCode.objects.get().tries, 1)
        self.assertEqual(self.send(email_code=code, school_email="other@lakeside.example").status_code, 400)
        self.assertEqual(self.send(email_code=code).status_code, 201)
        self.assertFalse(EmailCode.objects.exists())

    def test_a_code_stops_after_ten_minutes_or_five_wrong_guesses(self):
        self.send()
        code = mail.outbox[-1].subject.split()[-1]
        EmailCode.objects.update(tries=5)
        self.assertEqual(self.send(email_code=code).status_code, 400)
        EmailCode.objects.update(tries=0, expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.send(email_code=code).status_code, 400)

    def test_codes_are_not_sent_one_after_another_without_end(self):
        self.assertEqual(self.send().status_code, 202)
        self.assertEqual(self.send().status_code, 429)
        EmailCode.objects.update(sent_at=timezone.now() - timedelta(seconds=61), sends=5)
        self.assertEqual(self.send().status_code, 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_one_school_email_gets_one_account_in_each_product(self):
        self.assertEqual(self.ask().status_code, 201)
        again = self.ask(email="two@lakeside.example", school_name="Lakeside Two")
        self.assertEqual(again.status_code, 400)
        self.assertIn("already has an account", again.json()["detail"])
        self.assertEqual(self.ask(product="Accounting", email="acc@lakeside.example").status_code, 201)

    def test_when_the_email_cannot_be_sent_nothing_is_kept(self):
        with patch("accounts.services.send_mail", side_effect=OSError):
            self.assertEqual(self.send().status_code, 503)
        self.assertFalse(EmailCode.objects.exists() or SignupRequest.objects.exists())

    def test_bad_applications_are_refused(self):
        r = self.ask(email="admin@a.example", password="short").json()  # already a user, too short
        self.assertEqual(sorted(r), ["email", "password"])
        r = self.ask(email="no spaces!", school_email="nope", school_phone="call me", school_tin="12-34", school_address="").json()
        self.assertEqual(sorted(r), ["email", "school_address", "school_email", "school_phone", "school_tin"])
        self.assertEqual(self.ask().status_code, 201)
        self.assertIn("email", self.ask(first_name="Again").json())  # login name already waiting
        self.assertIn("school_name", self.ask(email="other@lakeside.example").json())  # school already waiting
        self.assertEqual(SignupRequest.objects.count(), 1)

    def test_telephone_number_must_be_a_philippine_landline(self):
        for good in ("(02) 8123 4567", "02-7123-4567", "+63 2 8123 4567", "(032) 234 5678", "+63 82 234 5678"):
            self.assertTrue(is_ph_landline(good), good)
        for bad in ("+63 912 345 6789", "0912 345 6789", "8123 4567", "(02) 123 4567", "(032) 2345 67890", "call me"):
            self.assertFalse(is_ph_landline(bad), bad)

    def test_first_and_last_name_are_required_middle_is_not(self):
        r = self.ask(first_name="", last_name="").json()
        self.assertEqual(sorted(r), ["first_name", "last_name"])
        self.assertEqual(self.ask(middle_name="").status_code, 201)
        self.assertEqual(SignupRequest.objects.get().name, "Lim, Pat")

    def test_a_school_that_is_already_a_client_cannot_apply(self):
        r = self.ask(school_name="school A")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already has an account", r.json()["school_name"][0])
        self.assertEqual(SignupRequest.objects.count(), 0)

    def test_only_the_super_admin_sees_and_answers_applications(self):
        self.ask()
        pk = SignupRequest.objects.get().pk
        for url, method in (("/api/v1/signup-requests/", "get"), (f"/api/v1/signup-requests/{pk}/approve/", "post"), (f"/api/v1/signup-requests/{pk}/", "delete")):
            self.assertIn(getattr(self.client, method)(url).status_code, (401, 403))
            sign_in_as(self.client, self.admin_a)
            self.assertEqual(getattr(self.client, method)(url).status_code, 403)
            self.client.cookies.clear()
        self.assertEqual(SignupRequest.objects.count(), 1)

    def test_approving_makes_the_trial_school_and_its_admin(self):
        self.ask()
        sign_in_as(self.client, self.super_admin)
        listed = self.client.get("/api/v1/signup-requests/").json()
        self.assertEqual((len(listed), listed[0]["similar_school"], "password" in listed[0]), (1, "", False))
        r = self.client.post(f"/api/v1/signup-requests/{listed[0]['id']}/approve/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SignupRequest.objects.count(), 0)
        user = User.objects.get(email=self.body["email"])
        self.assertEqual((user.role, user.status), ("School admin", "Active"))
        self.assertEqual((user.name, user.first_name, user.middle_name, user.last_name), ("Lim, Pat cruz", "Pat", "cruz", "Lim"))
        self.assertEqual((user.school.name, user.school.plan, user.school.email, user.school.phone), ("Lakeside School", "Trial", "office@lakeside.example", "(02) 8123 4567"))
        self.assertEqual((user.school.tin, user.school.address), ("123-456-789-000", "12 Mabini St."))
        self.assertEqual((user.school.barangay, user.school.city, user.school.province), ("Lahug", "Cebu City", "Cebu"))
        self.client.cookies.clear()
        login = self.client.post("/api/v1/auth/login/", {"email": self.body["email"], "password": self.body["password"]}, format="json")
        self.assertEqual(login.status_code, 200)

    def test_a_similar_name_goes_through_and_is_flagged(self):
        self.assertEqual(self.ask(school_name="School  A.").status_code, 201)
        sign_in_as(self.client, self.super_admin)
        self.assertEqual(self.client.get("/api/v1/signup-requests/").json()[0]["similar_school"], "School A")

    def test_approving_is_refused_when_the_school_name_was_taken_meanwhile(self):
        self.ask()
        make_school("Lakeside School")
        sign_in_as(self.client, self.super_admin)
        r = self.client.post(f"/api/v1/signup-requests/{SignupRequest.objects.get().pk}/approve/")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(email=self.body["email"]).exists())

    def test_denying_deletes_the_application_and_makes_no_user(self):
        self.ask()
        users = User.objects.count()
        sign_in_as(self.client, self.super_admin)
        self.assertEqual(self.client.delete(f"/api/v1/signup-requests/{SignupRequest.objects.get().pk}/").status_code, 204)
        self.assertEqual((SignupRequest.objects.count(), User.objects.count()), (0, users))
        self.client.cookies.clear()
        r = self.client.post("/api/v1/auth/login/", {"email": self.body["email"], "password": self.body["password"]}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_unanswered_applications_are_deleted_after_a_week(self):
        self.ask()
        SignupRequest.objects.update(created_at=timezone.now() - timedelta(days=8))
        sign_in_as(self.client, self.super_admin)
        self.assertEqual(self.client.get("/api/v1/signup-requests/").json(), [])
        self.assertEqual(SignupRequest.objects.count(), 0)


def _routes(patterns, prefix=""):
    found = []
    for p in patterns:
        route = prefix + str(p.pattern)
        found += [route.replace("<int:pk>", "1")] if isinstance(p, URLPattern) else _routes(p.url_patterns, route)
    return found


def _api_paths():
    """Every route under /api/v1/, with path converters filled in."""
    return [f"/{r}" for r in _routes(get_resolver().url_patterns) if r.startswith("api/v1/")]


class ProductSeparationTests(ApiTestCase):
    """A client registers for one product, and its users never get into the other."""

    def setUp(self):
        super().setUp()
        self.shop = School.objects.create(name="Corner Shop", product=School.Product.ACCOUNTING)
        self.owner = make_user("owner@shop.example", self.shop, "Accounting admin")

    def apply(self, **change):
        return sign_up(self.client, {**SignupTests.body, **change})

    def approve(self):
        sign_in_as(self.client, self.super_admin)
        return self.client.post(f"/api/v1/signup-requests/{SignupRequest.objects.get().pk}/approve/")

    def test_an_accounting_client_logs_in_at_once_on_a_30_day_trial(self):
        r = self.apply(product="Accounting", school_name="Lim Trading")
        self.assertEqual((r.status_code, r.json()["active"], SignupRequest.objects.count()), (201, True, 0))
        school = School.objects.get(name="Lim Trading")
        self.assertEqual((school.product, school.plan, school.trial_days_left, school.unseen), ("Accounting", "Trial", 30, True))
        r = APIClient().post("/api/v1/auth/login/", {"email": SignupTests.body["email"], "password": SignupTests.body["password"]}, format="json")
        self.assertEqual((r.status_code, r.json()["role"]), (200, "Accounting admin"))

    def test_an_application_without_a_product_is_for_the_school_system(self):
        self.assertEqual(self.apply().status_code, 201)
        self.assertEqual(self.approve().json()["role"], "School admin")
        self.assertEqual(self.apply(product="Payroll", email="x@y.example").status_code, 400)

    def test_the_same_name_may_register_once_for_each_product(self):
        self.assertEqual(self.apply(product="Accounting", school_name="School A").status_code, 201)
        r = self.apply(product="Accounting", school_name="corner shop", email="second@shop.example")
        self.assertIn("accounting admin", r.json()["school_name"][0])
        self.assertEqual(School.objects.filter(name="School A").count(), 2)

    def test_accounting_users_cannot_reach_any_school_endpoint(self):
        self.owner.groups.add(*Group.objects.filter(name__in=ROLE_NAMES))  # not even with school roles added by mistake
        sign_in_as(self.client, self.owner)
        self.assertEqual(self.client.get("/api/v1/auth/me/").status_code, 200)
        for pattern in get_resolver().url_patterns[1:]:
            for url in getattr(pattern, "url_patterns", []):
                route = str(url.pattern)
                if route.startswith(("auth/", "enroll/", "accounting/", "notices/", "visits/")) or "<" in route:  # visits/ is public and only takes a POST
                    continue
                self.assertEqual(self.client.get(f"/api/v1/{route}").status_code, 403, route)

    def test_a_role_of_the_other_product_opens_nothing(self):
        crossed = [make_user("x@a.example", self.school_a, "Accounting admin"), make_user("x@shop.example", self.shop, "School admin")]
        for user in crossed:
            r = APIClient().post("/api/v1/auth/login/", {"email": user.email, "password": PASSWORD}, format="json")
            self.assertEqual(r.status_code, 403, user.email)

    def test_roles_cannot_cross_products(self):
        sign_in_as(self.client, self.super_admin)
        new = {"name": "New", "email": "new@shop.example", "school": self.shop.pk, "password": "Typed-By-Admin-1"}
        self.assertEqual(self.client.post("/api/v1/users/", {**new, "role": "School admin"}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/v1/users/", {**new, "role": "Accounting admin"}, format="json").status_code, 201)
        for change in ({"role": "Accounting admin"}, {"school": self.shop.pk}):
            self.assertEqual(self.client.patch(f"/api/v1/users/{self.admin_a.pk}/", change, format="json").status_code, 400, change)
        sign_in_as(self.client, self.admin_a)
        r = self.client.post("/api/v1/school/users/", {"first_name": "A", "last_name": "B", "email": "b@a.example", "role": "Finance officer"}, format="json")
        self.assertIn("role", r.json())

    def test_an_accounting_school_has_no_student_registration_page(self):
        School.objects.filter(pk=self.shop.pk).update(registration_open=True)
        self.assertEqual(self.client.get(f"/api/v1/enroll/{self.shop.slug}/").status_code, 404)


class UrlAccessTests(ApiTestCase):
    """Typing a URL by hand must never get anyone further than their log in allows."""

    PUBLIC = {"/api/v1/visits/", "/api/v1/auth/csrf/", "/api/v1/auth/login/", "/api/v1/auth/refresh/", "/api/v1/auth/logout/", "/api/v1/auth/signup/", "/api/v1/auth/demo/", "/api/v1/enroll/<slug:slug>/",
              "/api/v1/register-teacher/<slug:slug>/",
              "/api/v1/accounting/register/<slug:slug>/", "/api/v1/accounting/register-employee/<slug:slug>/"}
    METHODS = ("get", "post", "patch", "delete")

    def csrf(self, client):
        client.get("/api/v1/auth/csrf/")
        return {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}

    def statuses(self, client, paths):
        headers = self.csrf(client)
        return {(m, p): getattr(client, m)(p, **headers).status_code for p in paths for m in self.METHODS}

    def test_the_route_list_is_found(self):
        self.assertGreater(len(_api_paths()), 20)

    def test_nobody_logged_out_reaches_a_private_route(self):
        private = [p for p in _api_paths() if p not in self.PUBLIC]
        bad = {k: s for k, s in self.statuses(self.client, private).items() if s not in (401, 403)}
        self.assertEqual(bad, {})

    def test_each_role_is_kept_to_its_own_routes(self):
        cashier = make_user("till@a.example", self.school_a, "Cashier")
        paths = [p for p in _api_paths() if p not in self.PUBLIC and p != "/api/v1/auth/me/" and p != "/api/v1/auth/password/change/"]
        own = {
            self.super_admin: ("/api/v1/users/", "/api/v1/student-lrns/", "/api/v1/schools/", "/api/v1/signup-requests/", "/api/v1/activity/", "/api/v1/schema/", "/api/v1/plans/", "/api/v1/platform-reports/", "/api/v1/announcements/"),
            self.admin_a: ("/api/v1/school/", "/api/v1/notices/", "/api/v1/chat/", "/api/v1/files/", "/api/v1/applications/", "/api/v1/students/", "/api/v1/logo/"),
            cashier: ("/api/v1/school-notices/", "/api/v1/cashier/", "/api/v1/notices/", "/api/v1/chat/", "/api/v1/files/", "/api/v1/students/", "/api/v1/logo/"),
            make_user("stu@a.example", self.school_a, "Student"): ("/api/v1/school-notices/", "/api/v1/portal/student/", "/api/v1/students/", "/api/v1/logo/"),
            make_user("par@a.example", self.school_a, "Parent"): ("/api/v1/school-notices/", "/api/v1/portal/children/", "/api/v1/students/", "/api/v1/logo/"),
            make_user("teach@a.example", self.school_a, "Teacher"): ("/api/v1/school-notices/", "/api/v1/portal/teacher/", "/api/v1/notices/", "/api/v1/chat/", "/api/v1/files/", "/api/v1/students/", "/api/v1/logo/"),
            make_user("regi@a.example", self.school_a, "Registrar"): ("/api/v1/school-notices/", "/api/v1/portal/registrar/", "/api/v1/notices/", "/api/v1/chat/", "/api/v1/files/", "/api/v1/applications/", "/api/v1/students/", "/api/v1/logo/"),
        }
        shop = School.objects.create(name="Corner Shop", product=School.Product.ACCOUNTING)
        own[make_user("payer@shop.example", shop, "Payer")] = ("/api/v1/accounting/my-account/", "/api/v1/accounting/logo/")
        own[make_user("employee@shop.example", shop, "Employee")] = ("/api/v1/accounting/my-payslips/", "/api/v1/accounting/logo/")
        for user, allowed in own.items():
            client = APIClient()
            sign_in_as(client, user)
            others = [p for p in paths if not p.startswith(allowed or "\0")]
            bad = {k: s for k, s in self.statuses(client, others).items() if s != 403}
            self.assertEqual(bad, {}, user.email)

    def test_api_answers_are_never_cached(self):
        self.assertEqual(self.client.get("/api/v1/auth/csrf/")["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/api/v1/users/")["Cache-Control"], "no-store")


class QaFixTests(ApiTestCase):
    def test_school_admin_create_user_ignores_a_status_field_instead_of_crashing(self):
        c = APIClient(); sign_in_as(c, self.admin_a)
        r = c.post("/api/v1/school/users/", {"name": "T", "email": "teach3", "role": "Teacher", "status": "Active", "employee": EMERGENCY, "password": "Typed-By-Admin-1"}, format="json")
        self.assertEqual((r.status_code, User.objects.get(email="teach3").status), (201, "Invited"))

    def test_signed_in_user_needs_the_current_password_to_change_it(self):
        c = APIClient(); sign_in_as(c, self.admin_a)
        url = "/api/v1/auth/password/change/"
        self.assertEqual(c.post(url, {"password": "Brand-New-Pass-77"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"password": "Brand-New-Pass-77", "current_password": "wrong"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {"password": "Brand-New-Pass-77", "current_password": PASSWORD}, format="json").status_code, 200)

    def test_a_busy_school_office_is_not_locked_out_but_one_account_cannot_be_guessed_at(self):
        for i in range(15):  # 15 different people from one address
            r = self.client.post("/api/v1/auth/login/", {"email": f"user{i}", "password": "x"}, format="json")
            self.assertEqual(r.status_code, 401)
        for _ in range(10):
            self.client.post("/api/v1/auth/login/", {"email": "admin@a.example", "password": "bad"}, format="json")
        self.assertEqual(self.client.post("/api/v1/auth/login/", {"email": "admin@a.example", "password": PASSWORD}, format="json").status_code, 429)

    def test_pages_cannot_be_framed_by_other_sites(self):
        self.assertEqual(self.client.get("/api/v1/auth/csrf/")["X-Frame-Options"], "SAMEORIGIN")


class EmployeeDetailsTests(ApiTestCase):
    url = "/api/v1/school/users/"

    def add(self, **more):
        sign_in_as(self.client, self.admin_a)
        body = {"first_name": "Lina", "last_name": "Cruz", "email": "lina.cruz", "role": "Teacher", "password": "Typed-By-Admin-1", **more}
        body["employee"] = {**EMERGENCY, **more.get("employee", {})}
        return self.client.post(self.url, body, format="json")

    def test_details_are_saved_edited_and_kept_out_of_the_list(self):
        uid = self.add(employee={"sss_no": "12-3456789-0", "position": "Teacher I", "birth_date": "1990-05-01"}).json()["id"]
        one = f"{self.url}{uid}/"
        self.assertEqual(self.client.get(one).json()["employee"]["sss_no"], "12-3456789-0")
        self.assertEqual(self.client.patch(one, {"employee": {"tin": "123-456-789"}}, format="json").status_code, 200)
        saved = self.client.get(one).json()["employee"]
        self.assertEqual((saved["tin"], saved["position"]), ("123-456-789", "Teacher I"))
        self.assertNotIn("employee", self.client.get(self.url).json()[0])

    def test_a_wrong_number_adds_nobody(self):
        r = self.add(employee={"sss_no": "123"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("sss_no", r.json()["employee"])
        self.assertFalse(User.objects.filter(email="lina.cruz").exists())

    def test_only_the_admin_of_the_same_school_can_read_them(self):
        uid = self.add(employee={"sss_no": "1234567890"}).json()["id"]
        sign_in_as(self.client, make_user("admin@b.example", self.school_b, "School admin"))
        self.assertEqual(self.client.get(f"{self.url}{uid}/").status_code, 404)
        sign_in_as(self.client, make_user("reg@a.example", self.school_a, "Registrar"))
        self.assertEqual(self.client.get(f"{self.url}{uid}/").status_code, 403)

    def test_an_employee_needs_an_emergency_contact(self):
        sign_in_as(self.client, self.admin_a)
        body = {"first_name": "Lina", "last_name": "Cruz", "email": "lina.cruz", "role": "Teacher", "password": "Typed-By-Admin-1"}
        for employee in ({}, {"employee": {**EMERGENCY, "emergency_phone": ""}}, {"employee": {**EMERGENCY, "address": ""}}, {"employee": {"position": "x"}}):
            self.assertEqual(self.client.post(self.url, {**body, **employee}, format="json").status_code, 400, employee)
        uid = self.add().json()["id"]
        r = self.client.patch(f"{self.url}{uid}/", {"employee": {"emergency_name": ""}}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_a_parent_gets_no_employee_record(self):
        uid = self.add(role="Parent", employee={"position": "x"}).json()["id"]
        self.assertFalse(User.objects.filter(pk=uid, employee__isnull=False).exists())


class TeacherRegistrationTests(ApiTestCase):
    url = "/api/v1/school/teacher-registrations/"

    def setUp(self):
        super().setUp()
        School.objects.filter(pk=self.school_a.pk).update(teacher_registration_open=True)
        sign_in_as(self.client, self.admin_a)

    def send(self, school=None, employee=None, **more):
        body = {"first_name": "Lina", "last_name": "Cruz", "email": "Lina@Cruz.example", "password": "my-own-password-1", "consent": True, **more}
        body["employee"] = {**EMERGENCY, "birth_date": "1990-05-01", "sss_no": "12-3456789-0", **(employee or {})}
        return APIClient().post(f"/api/v1/register-teacher/{(school or self.school_a).slug}/", body, format="json")

    def approve(self, pk, client=None, **more):
        one = self.client.get(f"{self.url}{pk}/").json()
        body = {k: one.get(k) for k in ("first_name", "last_name", "middle_name", "contact_number", "email", "employee")}
        return (client or self.client).post(f"{self.url}{pk}/approve/", {**body, "role": "Teacher", **more}, format="json")

    def test_a_teacher_registers_and_the_admin_adds_them_without_typing(self):
        sent = self.send(role="School admin")
        self.assertEqual(sent.status_code, 201, sent.content)
        self.assertFalse(User.objects.filter(email="lina@cruz.example").exists())
        [w] = self.client.get(self.url).json()
        self.assertEqual((w["number"], w["name"], w["on_file"], "employee" in w), (sent.json()["number"], "Cruz, Lina", False, False))
        self.assertEqual((w["has_password"], "password" in w, "password" in self.client.get(f"{self.url}{w['id']}/").json()), (True, False, False))
        log_in = lambda: APIClient().post("/api/v1/auth/login/", {"email": "lina@cruz.example", "password": "my-own-password-1"}, format="json").status_code
        self.assertEqual(log_in(), 401)  # not before the school adds them
        made = self.approve(w["id"])
        self.assertEqual(made.status_code, 201, made.content)
        self.assertNotIn("password", made.content.decode())
        user = User.objects.get(email="lina@cruz.example")
        self.assertEqual((user.school, user.role, user.employee.sss_no, str(user.employee.birth_date)), (self.school_a, "Teacher", "12-3456789-0", "1990-05-01"))
        self.assertEqual(log_in(), 200)
        self.assertEqual(self.client.get(self.url).json(), [])
        self.assertTrue(AuditEvent.objects.filter(school=self.school_a, text__contains="agreed to the privacy notice").exists())

    def test_one_sent_before_passwords_were_asked_needs_one_from_the_admin(self):
        from .models import TeacherRegistration

        self.send()
        TeacherRegistration.objects.update(password="")
        [w] = self.client.get(self.url).json()
        self.assertIs(w["has_password"], False)
        self.assertEqual(list(self.approve(w["id"]).json()), ["password"])
        self.assertEqual(self.approve(w["id"], password="Typed-By-Admin-1").status_code, 201)
        self.assertTrue(User.objects.get(email="lina@cruz.example").check_password("Typed-By-Admin-1"))

    def test_a_registration_is_added_once(self):
        self.send()
        [w] = self.client.get(self.url).json()
        body = {"first_name": "Lina", "last_name": "Cruz", "email": "lina2", "role": "Teacher", "employee": {**EMERGENCY}}
        self.assertEqual([self.client.post(f"{self.url}{w['id']}/approve/", {**body, "email": e}, format="json").status_code for e in ("lina2", "lina3")], [201, 400])
        self.assertFalse(User.objects.filter(email="lina3").exists())

    def test_a_mistake_keeps_the_registration(self):
        self.send()
        [w] = self.client.get(self.url).json()
        for wrong in ({"email": self.admin_a.email}, {"role": "School admin"}, {"employee": {}}):
            self.assertEqual(self.approve(w["id"], **wrong).status_code, 400, wrong)
        self.assertEqual(len(self.client.get(self.url).json()), 1)

    def test_what_the_form_refuses(self):
        for wrong in ({"consent": False}, {"last_name": ""}, {"email": self.admin_a.email}, {"employee": {"sss_no": "1"}}, {"employee": {"birth_date": None}}, {"employee": {"emergency_phone": ""}}, {"password": ""}, {"password": "1234567"}, {"password": "Lina@Cruz.example"}):
            self.assertEqual(self.send(**wrong).status_code, 400, wrong)
        self.assertEqual(self.send(website="x").status_code, 201)  # a bot is not told
        self.assertEqual(self.client.get(self.url).json(), [])
        self.assertEqual([self.send().status_code, self.send().status_code], [201, 400])  # sent twice

    def test_a_closed_form_takes_nothing_and_only_the_admin_opens_it(self):
        self.assertEqual(self.send(school=self.school_b).status_code, 400)
        form = f"/api/v1/register-teacher/{self.school_a.slug}/"
        self.assertEqual(APIClient().get(form).json(), {"school": "School A", "open": True})
        r = self.client.patch("/api/v1/school/", {"teacher_registration_open": False}, format="json")
        self.assertIs(r.json()["teacher_registration_open"], False)
        self.assertEqual((APIClient().get(form).json()["open"], self.send().status_code), (False, 400))
        sign_in_as(self.client, make_user("reg@a.example", self.school_a, "Registrar"))
        self.assertEqual(self.client.patch("/api/v1/school/", {"teacher_registration_open": True}, format="json").status_code, 403)
        shop = School.objects.create(name="Shop", product=School.Product.ACCOUNTING, teacher_registration_open=True)
        self.assertEqual(self.send(school=shop).status_code, 404)

    def test_another_school_sees_and_changes_nothing(self):
        self.send()
        pk = self.client.get(self.url).json()[0]["id"]
        other = APIClient()
        sign_in_as(other, make_user("admin@b.example", self.school_b, "School admin"))
        self.assertEqual(other.get(self.url).json(), [])
        self.assertEqual(other.get(f"{self.url}{pk}/").status_code, 404)
        self.assertEqual((other.delete(f"{self.url}{pk}/").status_code, self.approve(pk, client=other).status_code), (400, 400))
        self.assertFalse(User.objects.filter(email="lina@cruz.example").exists())
        sign_in_as(other, make_user("reg@a.example", self.school_a, "Registrar"))
        self.assertEqual((other.get(self.url).status_code, other.delete(f"{self.url}{pk}/").status_code), (403, 403))
        self.assertEqual(self.client.delete(f"{self.url}{pk}/").status_code, 204)
        self.assertEqual(self.client.get(self.url).json(), [])

    def test_a_name_already_on_file_is_marked(self):
        self.send()
        pk = self.client.get(self.url).json()[0]["id"]
        self.approve(pk)
        self.send(email="lina.again")
        self.assertIs(self.client.get(self.url).json()[0]["on_file"], True)
