from django.urls import path

from . import views

urlpatterns = [
    path("schools/", views.SchoolListCreateView.as_view(), name="schools"),
    path("logo/", views.LogoView.as_view(), name="school-logo"),
    path("schools/seen/", views.SchoolsSeenView.as_view(), name="schools-seen"),
    path("schools/<int:pk>/", views.SchoolDetailView.as_view(), name="school-detail"),
]
