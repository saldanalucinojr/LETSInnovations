from django.conf import settings
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework_simplejwt.authentication import JWTAuthentication

from . import services


ALLOWED_BEFORE_PASSWORD_CHANGE = {"/api/v1/auth/me/", "/api/v1/auth/password/change/", "/api/v1/auth/csrf/"}


class CookieJWTAuthentication(JWTAuthentication):
    """Read the access token from an HttpOnly cookie. Cookies are sent automatically by the browser,
    so every authenticated request must also pass Django's CSRF check (the same rule SessionAuthentication uses)."""

    def authenticate(self, request):
        raw = request.COOKIES.get(settings.AUTH_COOKIE_ACCESS)
        if raw is None:
            return None
        validated = self.get_validated_token(raw)
        user = self.get_user(validated)
        self._enforce_csrf(request)
        services.mark_seen(user)
        # Until the user replaces the password an admin made up, the only things they can do are read who they are,
        # set a new password, and log out.
        if user.must_change_password and request.path not in ALLOWED_BEFORE_PASSWORD_CHANGE:
            raise exceptions.PermissionDenied(
                {"detail": "Choose your own password before you continue.", "code": "password_change_required"}
            )
        return user, validated

    @staticmethod
    def _enforce_csrf(request):
        check = CSRFCheck(lambda req: None)
        check.process_request(request)
        reason = check.process_view(request, None, (), {})
        if reason:
            raise exceptions.PermissionDenied(f"CSRF check failed: {reason}")


from drf_spectacular.extensions import OpenApiAuthenticationExtension  # noqa: E402


class CookieJWTScheme(OpenApiAuthenticationExtension):
    target_class = "accounts.authentication.CookieJWTAuthentication"
    name = "cookieAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": "lets_access"}
