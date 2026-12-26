class NoStoreApiMiddleware:
    """API answers hold school data, so browsers and shared computers must never keep a copy."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
