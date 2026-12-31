from django.urls import path

from . import views

urlpatterns = [
    path("announcements/", views.AnnouncementsView.as_view(), name="announcements"),
    path("announcements/<int:pk>/", views.AnnouncementView.as_view(), name="announcement"),
    path("announcements/<int:pk>/end/", views.AnnouncementEndView.as_view(), name="announcement-end"),
    path("announcements/<int:pk>/readers/", views.AnnouncementReadersView.as_view(), name="announcement-readers"),
    path("notices/", views.NoticesView.as_view(), name="notices"),
    path("notices/<int:pk>/read/", views.NoticeReadView.as_view(), name="notice-read"),
    path("school/announcements/", views.SchoolAnnouncementsView.as_view(), name="school-announcements"),
    path("school/announcements/<int:pk>/", views.SchoolAnnouncementView.as_view(), name="school-announcement"),
    path("school/announcements/<int:pk>/end/", views.SchoolAnnouncementEndView.as_view(), name="school-announcement-end"),
    path("school-notices/", views.SchoolNoticesView.as_view(), name="school-notices"),
    path("school-notices/<int:pk>/read/", views.SchoolNoticeReadView.as_view(), name="school-notice-read"),
]
