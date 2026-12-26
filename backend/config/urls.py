from django.conf import settings
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView

from accounts.permissions import IsSuperAdmin

urlpatterns = [
    path("api/v1/schema/", SpectacularAPIView.as_view(permission_classes=[IsSuperAdmin]), name="schema"),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("schools.urls")),
    path("api/v1/", include("cashier.urls")),
    path("api/v1/", include("academics.urls")),
    path("api/v1/", include("chat.urls")),
    path("api/v1/", include("enrollment.urls")),
]

if settings.DEBUG:
    # Development only: Django serves the static frontend so the site and API share one origin.
    from django.views.static import serve

    urlpatterns += [
        path("", serve, {"path": "index.html", "document_root": settings.FRONTEND_DIR}),
        re_path(r"^(?P<path>.*)$", serve, {"document_root": settings.FRONTEND_DIR}),
    ]
