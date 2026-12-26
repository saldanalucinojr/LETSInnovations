from django.test import SimpleTestCase, override_settings


@override_settings(SECURE_SSL_REDIRECT=False)
class FrontendTests(SimpleTestCase):
    def test_django_serves_the_site_without_debug(self):
        for url in ("/", "/school.html", "/js/api.js"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN", url)
            response.close()

    def test_nothing_outside_the_frontend_is_served(self):
        for url in ("/.env", "/manage.py", "/..%2Fbackend%2F.env"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
