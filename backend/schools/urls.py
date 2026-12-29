from django.urls import path

from . import views

urlpatterns = [
    path("address-suggestions/", views.AddressSuggestionsView.as_view(), name="address-suggestions"),
    path("schools/", views.SchoolListCreateView.as_view(), name="schools"),
    path("logo/", views.LogoView.as_view(), name="school-logo"),
    path("schools/<int:pk>/", views.SchoolDetailView.as_view(), name="school-detail"),
]
