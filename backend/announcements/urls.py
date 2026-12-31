from django.urls import path

from . import views

urlpatterns = [
    path("announcements/", views.AnnouncementsView.as_view(), name="announcements"),
    path("announcements/<int:pk>/", views.AnnouncementView.as_view(), name="announcement"),
    path("announcements/<int:pk>/end/", views.AnnouncementEndView.as_view(), name="announcement-end"),
    path("announcements/<int:pk>/readers/", views.AnnouncementReadersView.as_view(), name="announcement-readers"),
    path("notices/", views.NoticesView.as_view(), name="notices"),
    path("notices/<int:pk>/read/", views.NoticeReadView.as_view(), name="notice-read"),
]
