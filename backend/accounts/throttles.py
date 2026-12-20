from rest_framework.throttling import SimpleRateThrottle


class LoginNameThrottle(SimpleRateThrottle):
    """Limits guesses at one account from one address. Many people can still log in from the same school network."""

    scope = "login"

    def get_cache_key(self, request, view):
        name = str(request.data.get("email", "")).strip().lower()[:254] if hasattr(request.data, "get") else ""
        return self.cache_format % {"scope": self.scope, "ident": f"{self.get_ident(request)}:{name}"}


class LoginIpThrottle(SimpleRateThrottle):
    """A high ceiling per address, so one machine cannot try accounts without end."""

    scope = "login_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
