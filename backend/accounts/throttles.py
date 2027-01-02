from django.core.cache import cache
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle

DEMO_CHANGES = 500


class DemoChangesThrottle(BaseThrottle):
    """A demo school takes this many changes in its life, so a script cannot fill the database real schools use. Reading stays open."""

    def allow_request(self, request, view):
        school = getattr(request.user, "school", None)
        if request.method in SAFE_METHODS or school is None or not school.is_demo:
            return True
        # A list, such as an upload of students, costs as much as it holds. File uploads are not read here: their view checks the size first.
        lists = [v for v in request.data.values() if isinstance(v, list)] if "json" in request.content_type and isinstance(request.data, dict) else []
        cost = max(1, sum(map(len, lists)))
        key = f"demo_changes_{school.pk}"
        used = cache.get(key, 0)
        if used + cost > DEMO_CHANGES:
            raise PermissionDenied(
                f"A demo school takes up to {DEMO_CHANGES} changes, and this one has {DEMO_CHANGES - used} left. You can still look around, or register to get your own account.")
        # shortcut: two requests at the same moment may count as one, use an atomic counter if the limit must be exact
        cache.set(key, used + cost, 2 * 24 * 60 * 60)
        return True


class LoginNameThrottle(SimpleRateThrottle):
    """Limits guesses at one account from one address. Many people can still log in from the same school network."""

    scope = "login"

    def get_cache_key(self, request, view):
        name = str(request.data.get("email", "")).strip().lower()[:254] if hasattr(request.data, "get") else ""
        return self.cache_format % {"scope": self.scope, "ident": f"{self.get_ident(request)}:{name}"}


class VisitThrottle(SimpleRateThrottle):
    """So one address cannot inflate the visitor count or fill its table."""

    scope = "visit"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class SignupCodeThrottle(SimpleRateThrottle):
    """So one address cannot make the site email code after code. Typing the code is not counted."""

    scope = "signup_code"

    def get_cache_key(self, request, view):
        if hasattr(request.data, "get") and request.data.get("email_code"):
            return None
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginIpThrottle(SimpleRateThrottle):
    """A high ceiling per address, so one machine cannot try accounts without end."""

    scope = "login_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
