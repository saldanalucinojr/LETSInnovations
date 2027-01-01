from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view(), name="csrf"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/password/change/", views.PasswordChangeView.as_view(), name="password-change"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("signup-requests/", views.SignupRequestListView.as_view(), name="signup-requests"),
    path("signup-requests/<int:pk>/approve/", views.SignupRequestApproveView.as_view(), name="signup-approve"),
    path("signup-requests/<int:pk>/", views.SignupRequestDenyView.as_view(), name="signup-deny"),
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("users/", views.SchoolUserListCreateView.as_view(), name="users"),
    path("users/<int:pk>/", views.SchoolUserDetailView.as_view(), name="user-detail"),
    path("users/<int:pk>/password/", views.SchoolUserPasswordView.as_view(), name="user-password"),
    path("school/", views.OwnSchoolView.as_view(), name="own-school"),
    path("portal/registrar/parents/", views.RegistrarParentsView.as_view(), name="portal-registrar-parents"),
    path("portal/registrar/staff/", views.RegistrarStaffView.as_view(), name="portal-registrar-staff"),
    path("school/users/", views.OwnSchoolUsersView.as_view(), name="own-school-users"),
    path("school/users/<int:pk>/", views.OwnSchoolUserDetailView.as_view(), name="own-school-user-detail"),
    path("school/users/<int:pk>/password/", views.OwnSchoolUserPasswordView.as_view(), name="own-school-user-password"),
    path("register-teacher/<slug:slug>/", views.RegisterTeacherView.as_view(), name="register-teacher"),
    path("school/teacher-registrations/", views.TeacherRegistrationListView.as_view(), name="teacher-registrations"),
    path("school/teacher-registrations/<int:pk>/", views.TeacherRegistrationDetailView.as_view(), name="teacher-registration"),
    path("school/teacher-registrations/<int:pk>/approve/", views.TeacherRegistrationApproveView.as_view(), name="teacher-registration-approve"),
    path("school/activity/", views.OwnSchoolActivityView.as_view(), name="own-school-activity"),
    path("activity/", views.ActivityView.as_view(), name="activity"),
]
