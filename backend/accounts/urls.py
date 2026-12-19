from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view(), name="csrf"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/password/change/", views.PasswordChangeView.as_view(), name="password-change"),
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("users/", views.SchoolUserListCreateView.as_view(), name="users"),
    path("users/<int:pk>/", views.SchoolUserDetailView.as_view(), name="user-detail"),
    path("users/<int:pk>/password/", views.SchoolUserPasswordView.as_view(), name="user-password"),
    path("school/", views.OwnSchoolView.as_view(), name="own-school"),
    path("school/users/", views.OwnSchoolUsersView.as_view(), name="own-school-users"),
    path("school/users/<int:pk>/", views.OwnSchoolUserDetailView.as_view(), name="own-school-user-detail"),
    path("school/activity/", views.OwnSchoolActivityView.as_view(), name="own-school-activity"),
    path("activity/", views.ActivityView.as_view(), name="activity"),
]
