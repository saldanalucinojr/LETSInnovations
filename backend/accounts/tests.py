from django.contrib.auth.models import Group
from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from accounts import services
from accounts.models import User
from accounts.roles import ROLE_NAMES
from schools.models import School

PASSWORD = "correct-horse-battery-9"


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

    def test_registrar_with_correct_password_is_refused_with_no_session(self):
        make_user("reg@a.example", self.school_a, "Registrar")
        r = self.client.post(self.url, {"email": "reg@a.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("cannot open a dashboard", r.json()["detail"])
        self.assertNotIn("lets_access", r.cookies)

    def test_user_at_suspended_school_cannot_log_in(self):
        self.school_a.status = School.Status.SUSPENDED
        self.school_a.save()
        r = self.client.post(self.url, {"email": "admin@a.example", "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_login_is_rate_limited(self):
        for _ in range(5):
            self.client.post(self.url, {"email": "root@letsolution.example", "password": "bad"}, format="json")
        r = self.client.post(self.url, {"email": "root@letsolution.example", "password": "bad"}, format="json")
        self.assertEqual(r.status_code, 429)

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
        sign_in_as(self.client, make_user("reg@a.example", self.school_a, "Registrar"))
        self.assertEqual(self.client.post("/api/v1/auth/refresh/").status_code, 401)

    def test_authenticated_writes_need_a_csrf_token(self):
        strict = APIClient(enforce_csrf_checks=True)
        sign_in_as(strict, self.super_admin)
        r = strict.post("/api/v1/schools/", {"name": "Z", "plan": "Trial", "admin_email": "z@z.example"}, format="json")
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
        self.assertEqual(sorted(Group.objects.values_list("name", flat=True)), sorted(ROLE_NAMES))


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
        payload = {"name": "New Person", "email": "New@A.example", "school": self.school_a.pk, "role": "School admin"}
        r = self.client.post("/api/v1/users/", payload, format="json")
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertEqual((body["status"], body["role"], body["email"]), ("Invited", "School admin", "new@a.example"))
        self.assertFalse(User.objects.get(pk=body["id"]).has_usable_password())
        self.assertEqual(self.client.get("/api/v1/activity/").json()[0]["text"], "New Person was invited to School A as School admin")

    def test_school_admin_can_be_created_with_a_username_and_password_and_log_in_at_once(self):
        base = {"name": "Pat", "school": self.school_a.pk, "role": "School admin"}
        r = self.client.post("/api/v1/users/", {**base, "email": "Pat.Admin", "password": "Tr0ub4dor-and-3"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()["email"], r.json()["status"]), ("pat.admin", "Active"))
        fresh = APIClient()
        self.assertEqual(fresh.post("/api/v1/auth/login/", {"email": "PAT.admin", "password": "Tr0ub4dor-and-3"}, format="json").status_code, 200)

    def test_password_given_on_create_must_be_strong_and_names_must_be_valid(self):
        base = {"name": "Pat", "school": self.school_a.pk, "role": "School admin", "email": "pat2"}
        self.assertIn("password", self.client.post("/api/v1/users/", {**base, "password": "short"}, format="json").json())
        self.assertIn("email", self.client.post("/api/v1/users/", {**base, "email": "a b"}, format="json").json())
        self.assertFalse(User.objects.filter(email="pat2").exists())

    def test_super_admin_resets_a_password_and_old_sessions_end(self):
        victim = self.admin_a
        client = APIClient()
        client.post("/api/v1/auth/login/", {"email": victim.email, "password": PASSWORD}, format="json")
        refresh_cookie = client.cookies["lets_refresh"].value
        r = self.client.post(f"/api/v1/users/{victim.pk}/password/", {"password": "N3w-Passw0rd-Here"}, format="json")
        self.assertEqual(r.status_code, 204)
        other = APIClient()
        self.assertEqual(other.post("/api/v1/auth/login/", {"email": victim.email, "password": PASSWORD}, format="json").status_code, 401)
        self.assertEqual(other.post("/api/v1/auth/login/", {"email": victim.email, "password": "N3w-Passw0rd-Here"}, format="json").status_code, 200)
        client.cookies["lets_refresh"] = refresh_cookie
        self.assertEqual(client.post("/api/v1/auth/refresh/").status_code, 401)
        self.assertIn("password", self.client.post(f"/api/v1/users/{victim.pk}/password/", {"password": "123"}, format="json").json())

    def test_password_reset_is_super_admin_only_and_never_for_super_admins(self):
        self.assertEqual(self.client.post(f"/api/v1/users/{self.super_admin.pk}/password/", {"password": "N3w-Passw0rd-Here"}, format="json").status_code, 404)
        sign_in_as(self.client, self.admin_a)
        self.assertEqual(self.client.post(f"/api/v1/users/{self.user_b.pk}/password/", {"password": "N3w-Passw0rd-Here"}, format="json").status_code, 403)

    def test_super_admin_can_only_create_school_admins(self):
        r = self.client.post("/api/v1/users/", {"name": "X", "email": "x@a.example", "school": self.school_a.pk, "role": "Cashier"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("role", r.json())

    def test_create_user_rejects_duplicate_email_unknown_role_and_unknown_school(self):
        base = {"name": "X", "email": "x@a.example", "school": self.school_a.pk, "role": "School admin"}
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

    def test_create_school_also_invites_its_admin(self):
        r = self.client.post("/api/v1/schools/", {"name": "School C", "plan": "Trial", "admin_email": "boss@c.example"}, format="json")
        self.assertEqual(r.status_code, 201)
        admin = User.objects.get(email="boss@c.example")
        self.assertEqual((admin.school_id, admin.role, admin.status), (r.json()["id"], "School admin", "Invited"))

    def test_school_name_is_unique_ignoring_case(self):
        r = self.client.post("/api/v1/schools/", {"name": "school a", "plan": "Trial", "admin_email": "q@q.example"}, format="json")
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
            {"name": "New", "email": "n@a.example", "role": "Registrar", "school": self.school_b.pk},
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
        r = self.client.patch(url, {"role": "Accountant", "status": "Suspended"}, format="json")
        self.assertEqual((r.json()["role"], r.json()["status"]), ("Accountant", "Suspended"))
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_duplicate_email_across_schools_is_refused(self):
        r = self.client.post("/api/v1/school/users/", {"name": "X", "email": "CASH@b.example", "role": "Cashier"}, format="json")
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


class PasswordSetupTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.invited = User.objects.create_user("new@a.example", None, name="New Hire", school=self.school_a, status=User.Status.INVITED)
        self.invited.groups.set([Group.objects.get(name="School admin")])
        self.cash_b = make_user("cash@b.example", self.school_b, "Cashier")

    def link_parts(self, client, user_id, prefix="/api/v1/school/users"):
        r = client.post(f"{prefix}/{user_id}/setup-link/")
        self.assertEqual(r.status_code, 200, r.content)
        fragment = r.json()["url"].split("#")[1]
        return dict(p.split("=") for p in fragment.split("&"))

    def test_full_flow_set_password_then_log_in(self):
        sign_in_as(self.client, self.admin_a)
        parts = self.link_parts(self.client, self.invited.pk)
        anon = APIClient()
        r = anon.post("/api/v1/auth/password/setup/", {**parts, "password": "a-Strong-pass-77"}, format="json")
        self.assertEqual(r.status_code, 204)
        login = anon.post("/api/v1/auth/login/", {"email": "new@a.example", "password": "a-Strong-pass-77"}, format="json")
        self.assertEqual(login.status_code, 200)

    def test_link_works_once(self):
        sign_in_as(self.client, self.admin_a)
        parts = self.link_parts(self.client, self.invited.pk)
        anon = APIClient()
        self.assertEqual(anon.post("/api/v1/auth/password/setup/", {**parts, "password": "a-Strong-pass-77"}, format="json").status_code, 204)
        again = anon.post("/api/v1/auth/password/setup/", {**parts, "password": "another-Strong-88"}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_weak_password_is_refused_and_link_stays_usable(self):
        sign_in_as(self.client, self.admin_a)
        parts = self.link_parts(self.client, self.invited.pk)
        anon = APIClient()
        weak = anon.post("/api/v1/auth/password/setup/", {**parts, "password": "short"}, format="json")
        self.assertEqual(weak.status_code, 400)
        self.assertIn("password", weak.json())
        self.assertEqual(anon.post("/api/v1/auth/password/setup/", {**parts, "password": "a-Strong-pass-77"}, format="json").status_code, 204)

    def test_tampered_token_and_unknown_uid_are_refused(self):
        sign_in_as(self.client, self.admin_a)
        parts = self.link_parts(self.client, self.invited.pk)
        anon = APIClient()
        for bad in ({**parts, "token": "abc-123"}, {**parts, "uid": "ZZ"}):
            r = anon.post("/api/v1/auth/password/setup/", {**bad, "password": "a-Strong-pass-77"}, format="json")
            self.assertEqual(r.status_code, 400)

    def test_link_dies_when_user_is_suspended(self):
        sign_in_as(self.client, self.admin_a)
        parts = self.link_parts(self.client, self.invited.pk)
        self.invited.status = User.Status.SUSPENDED
        self.invited.save()
        r = APIClient().post("/api/v1/auth/password/setup/", {**parts, "password": "a-Strong-pass-77"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_no_link_for_a_user_who_already_has_a_working_account(self):
        sign_in_as(self.client, self.admin_a)
        peer = make_user("peer@a.example", self.school_a, "Cashier")
        self.assertEqual(self.client.post(f"/api/v1/school/users/{peer.pk}/setup-link/").status_code, 400)

    def test_school_admin_cannot_make_a_link_for_another_school(self):
        sign_in_as(self.client, self.admin_a)
        self.cash_b.status = User.Status.INVITED
        self.cash_b.save()
        self.assertEqual(self.client.post(f"/api/v1/school/users/{self.cash_b.pk}/setup-link/").status_code, 404)

    def test_super_admin_can_make_a_link_and_other_roles_cannot(self):
        sign_in_as(self.client, self.super_admin)
        self.link_parts(self.client, self.invited.pk, prefix="/api/v1/users")
        cashier = APIClient()
        sign_in_as(cashier, make_user("cash@a.example", self.school_a, "Cashier"))
        self.assertEqual(cashier.post(f"/api/v1/school/users/{self.invited.pk}/setup-link/").status_code, 403)
        self.assertEqual(APIClient().post(f"/api/v1/users/{self.invited.pk}/setup-link/").status_code, 401)

    def test_setup_requires_csrf_and_is_rate_limited(self):
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(strict.post("/api/v1/auth/password/setup/", {"uid": "a", "token": "b", "password": "x"}, format="json").status_code, 403)
        anon = APIClient()
        for _ in range(10):
            anon.post("/api/v1/auth/password/setup/", {"uid": "a", "token": "b", "password": "x"}, format="json")
        self.assertEqual(anon.post("/api/v1/auth/password/setup/", {"uid": "a", "token": "b", "password": "x"}, format="json").status_code, 429)
