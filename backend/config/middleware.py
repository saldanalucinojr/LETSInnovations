from django.conf import settings


class VisitorAddressMiddleware:
    """Takes the visitor's address from the header the host's edge sets, so the limits never count a proxy's own address.
    Off unless CLIENT_IP_HEADER is set: anywhere else a caller could write that header themselves."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.key = "HTTP_" + settings.CLIENT_IP_HEADER.upper().replace("-", "_")

    def __call__(self, request):
        if settings.CLIENT_IP_HEADER and (address := request.META.get(self.key)):
            request.META["REMOTE_ADDR"] = request.META["HTTP_X_FORWARDED_FOR"] = address
        return self.get_response(request)


class NoStoreApiMiddleware:
    """API answers hold school data, so browsers and shared computers must never keep a copy."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
