from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from accounts.permissions import IsSuperAdmin

urlpatterns = [
    path("api/v1/schema/", SpectacularAPIView.as_view(permission_classes=[IsSuperAdmin]), name="schema"),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("schools.urls")),
    path("api/v1/", include("cashier.urls")),
    path("api/v1/", include("academics.urls")),
    path("api/v1/", include("chat.urls")),
    path("api/v1/", include("files.urls")),
    path("api/v1/", include("enrollment.urls")),
    path("api/v1/", include("accounting.urls")),
    path("api/v1/", include("payroll.urls")),
    path("api/v1/", include("insights.urls")),
    path("api/v1/", include("announcements.urls")),
]
