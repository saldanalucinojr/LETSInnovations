from functools import partial

from django.conf import settings
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError

from . import selectors, services
from enrollment.selectors import school_by_slug_or_404
from enrollment.services import new_transaction_no
from schools import selectors as school_selectors, services as school_services
from schools.serializers import OwnSchoolUpdateSerializer, SchoolSerializer

from . import roles
from .permissions import IsSchoolAdmin, IsSuperAdmin, IsRegistrar
from .throttles import LoginIpThrottle, LoginNameThrottle, SignupCodeThrottle
from .serializers import (
    PasswordSerializer,
    StaffPresenceSerializer,
    AuditEventSerializer,
    EmployeeSerializer,
    TeacherRegistrationDetailSerializer,
    TeacherRegistrationSerializer,
    TeacherSubmitSerializer,
    LoginSerializer,
    MeSerializer,
    OwnSchoolUserWriteSerializer,
    PasswordChangeSerializer,
    SchoolUserSerializer,
    SchoolUserWriteSerializer,
    SignupRequestSerializer,
    SignupSerializer,
)

ACCESS_SECONDS = 15 * 60
REFRESH_SECONDS = 7 * 24 * 3600


def _cookie_args():
    return {
        "httponly": True,
        "secure": settings.AUTH_COOKIE_SECURE,
        "samesite": settings.AUTH_COOKIE_SAMESITE,
        "domain": settings.AUTH_COOKIE_DOMAIN,
    }


def set_auth_cookies(response, access, refresh):
    response.set_cookie(settings.AUTH_COOKIE_ACCESS, access, max_age=ACCESS_SECONDS, path="/", **_cookie_args())
    response.set_cookie(
        settings.AUTH_COOKIE_REFRESH, refresh, max_age=REFRESH_SECONDS, path=settings.AUTH_COOKIE_REFRESH_PATH, **_cookie_args()
    )


def clear_auth_cookies(response):
    kw = {"domain": settings.AUTH_COOKIE_DOMAIN, "samesite": settings.AUTH_COOKIE_SAMESITE}
    response.delete_cookie(settings.AUTH_COOKIE_ACCESS, path="/", **kw)
    response.delete_cookie(settings.AUTH_COOKIE_REFRESH, path=settings.AUTH_COOKIE_REFRESH_PATH, **kw)


# ---------- authentication ----------
@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: OpenApiResponse(description="Sets the csrftoken cookie.")})
    def get(self, request):
        return Response({"csrf": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginNameThrottle, LoginIpThrottle]

    @extend_schema(request=LoginSerializer, responses={200: MeSerializer, 401: None, 403: None, 429: None})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = services.login_dashboard_user(**serializer.validated_data)
        except services.InvalidCredentials:
            if services.signup_waiting(**serializer.validated_data):
                return Response({"detail": "Your account is waiting for the super admin to approve it."}, status=status.HTTP_403_FORBIDDEN)
            return Response({"detail": "Email, username or password is wrong."}, status=status.HTTP_401_UNAUTHORIZED)
        except services.NotAllowed:
            return Response(
                {"detail": "This account cannot open a dashboard yet."}, status=status.HTTP_403_FORBIDDEN
            )
        access, refresh = services.issue_tokens(user)
        response = Response(MeSerializer(user).data)
        set_auth_cookies(response, access, refresh)
        return response


@method_decorator(csrf_protect, name="dispatch")
class RefreshView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={204: None, 401: None})
    def post(self, request):
        raw = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        try:
            if not raw:
                raise TokenError("No refresh token")
            access, refresh = services.rotate_tokens(raw)
        except Exception:  # any invalid, expired, revoked or unauthorised token ends the session
            response = Response({"detail": "Your session has ended. Log in again."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_auth_cookies(response)
            return response
        response = Response(status=status.HTTP_204_NO_CONTENT)
        set_auth_cookies(response, access, refresh)
        return response


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        raw = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        if raw:
            services.revoke_refresh_token(raw)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)


# ---------- super admin: school users ----------
class SchoolUserListCreateView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=SchoolUserSerializer(many=True))
    def get(self, request):
        school_id = request.query_params.get("school")
        users = selectors.list_school_users(school_id=int(school_id) if school_id and school_id.isdigit() else None)
        return Response(SchoolUserSerializer(users, many=True).data)

    @extend_schema(request=SchoolUserWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request):
        serializer = SchoolUserWriteSerializer(data=request.data, context={"creating": True})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = services.create_school_user(
            actor=request.user, name=data["name"], email=data["email"], password=data["password"], school=data["school"], role=data["role"]
        )
        return Response(SchoolUserSerializer(selectors.get_school_user_or_404(user.pk)).data, status=status.HTTP_201_CREATED)


class SchoolUserDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=SchoolUserWriteSerializer, responses=SchoolUserSerializer)
    def patch(self, request, pk):
        user = selectors.get_school_user_or_404(pk)
        serializer = SchoolUserWriteSerializer(data=request.data, partial=True, context={"user_id": user.pk, "user": user})
        serializer.is_valid(raise_exception=True)
        services.update_school_user(actor=request.user, user=user, data=serializer.validated_data)
        return Response(SchoolUserSerializer(selectors.get_school_user_or_404(pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        user = selectors.get_school_user_or_404(pk)
        if selectors.has_kept_records(user):
            return Response({"detail": f"{user.name} is named on the school's invoices, receipts or payrolls, so the account must stay. Suspend it instead."}, status=status.HTTP_400_BAD_REQUEST)
        services.delete_school_user(actor=request.user, user=user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ActivityView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(selectors.recent_events(), many=True).data)


# ---------- school admin: own school only ----------
class OwnSchoolView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolSerializer)
    def get(self, request):
        return Response(SchoolSerializer(school_selectors.find_school(request.user.school_id)).data)

    @extend_schema(request=OwnSchoolUpdateSerializer, responses=SchoolSerializer)
    def patch(self, request):
        school = school_selectors.find_school(request.user.school_id)
        serializer = OwnSchoolUpdateSerializer(data=request.data, context={"school": school})
        serializer.is_valid(raise_exception=True)
        school_services.update_own_school(actor=request.user, school=school, data=dict(serializer.validated_data))
        return Response(SchoolSerializer(school).data)


def _add_to_own_school(request, incoming, create=services.create_user_in_own_school, registration=None):
    """Create a user in the caller's school and, for a parent, link their children."""
    serializer = OwnSchoolUserWriteSerializer(data=incoming, context={"creating": True, "registration": registration})
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)
    children = data.pop("students", [])
    data.pop("status", None)  # a new user always starts Invited
    user = create(actor=request.user, **data)
    if children and data["role"] == "Parent":
        from cashier import services as cashier_services

        cashier_services.link_parent(school_id=request.user.school_id, parent=user, student_ids=children)
    return Response(SchoolUserSerializer(selectors.get_user_of_school_or_404(request.user.school_id, user.pk)).data, status=status.HTTP_201_CREATED)


class RegistrarParentsView(APIView):
    """A registrar adds parent accounts, and nothing else: the role is fixed here, not taken from the request."""

    permission_classes = [IsRegistrar]

    @extend_schema(request=OwnSchoolUserWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request):
        data = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
        return _add_to_own_school(request, {**data, "role": roles.PARENT})


class RegistrarStaffView(APIView):
    permission_classes = [IsRegistrar]

    @extend_schema(responses=StaffPresenceSerializer(many=True))
    def get(self, request):
        return Response(StaffPresenceSerializer(selectors.staff_of_school(request.user.school_id), many=True).data)


class OwnSchoolUsersView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolUserSerializer(many=True))
    def get(self, request):
        return Response(SchoolUserSerializer(selectors.users_of_school(request.user.school_id), many=True).data)

    @extend_schema(request=OwnSchoolUserWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request):
        return _add_to_own_school(request, request.data)


class OwnSchoolUserDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolUserSerializer)
    def get(self, request, pk):
        """One user with their employee details. The list never carries them: they hold government ID numbers."""
        user = selectors.get_user_of_school_or_404(request.user.school_id, pk)
        return Response({**SchoolUserSerializer(user).data, "employee": EmployeeSerializer(selectors.employee_of(user)).data})

    @extend_schema(request=OwnSchoolUserWriteSerializer, responses=SchoolUserSerializer)
    def patch(self, request, pk):
        user = selectors.get_user_of_school_or_404(request.user.school_id, pk)
        serializer = OwnSchoolUserWriteSerializer(data=request.data, partial=True, context={"user_id": user.pk})
        serializer.is_valid(raise_exception=True)
        try:
            services.update_user_in_own_school(actor=request.user, user=user, data=serializer.validated_data)
        except services.SelfChange:
            return Response({"detail": "You cannot change your own role or status."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(SchoolUserSerializer(selectors.get_user_of_school_or_404(request.user.school_id, pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        user = selectors.get_user_of_school_or_404(request.user.school_id, pk)
        try:
            services.delete_user_in_own_school(actor=request.user, user=user)
        except services.SelfChange:
            return Response({"detail": "You cannot remove your own account."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class OwnSchoolUserPasswordView(APIView):
    """A school admin types a new password for one of their own school's users."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=PasswordSerializer, responses={204: None})
    def post(self, request, pk):
        user = selectors.get_user_of_school_or_404(request.user.school_id, pk)
        if user.pk == request.user.pk:
            return Response({"detail": "Change your own password from your profile."}, status=status.HTTP_400_BAD_REQUEST)
        return _set_password(request, user)


# ---------- teachers who register themselves ----------
class RegisterTeacherView(APIView):
    """A school's public form: a teacher types their own details once. The school is the one in the link."""

    authentication_classes = []
    permission_classes = [AllowAny]
    # No limit per address: many people register from one school's Wi-Fi. MAX_PENDING stops a flood.

    @extend_schema(responses=inline_serializer("RegisterTeacherSchool", {"school": serializers.CharField(), "open": serializers.BooleanField()}))
    def get(self, request, slug):
        school = school_by_slug_or_404(slug)
        return Response({"school": school.name, "open": services.teacher_registration_open(school)})

    @extend_schema(request=TeacherSubmitSerializer, responses={201: inline_serializer("RegisterTeacherSent", {"number": serializers.CharField()})})
    def post(self, request, slug):
        school = school_by_slug_or_404(slug)
        if hasattr(request.data, "get") and request.data.get("website"):
            return Response({"number": new_transaction_no()}, status=status.HTTP_201_CREATED)  # a hidden box only a bot fills in; nothing is saved and it is not told
        serializer = TeacherSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            registration = services.submit_teacher_registration(school=school, **serializer.validated_data)
        except services.RegistrationRefused as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"number": registration.number}, status=status.HTTP_201_CREATED)


class TeacherRegistrationListView(APIView):
    """Also polled by the notification bell."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=TeacherRegistrationSerializer(many=True))
    def get(self, request):
        return Response(TeacherRegistrationSerializer(selectors.teacher_registrations_of(request.user.school_id), many=True).data)


class TeacherRegistrationDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=TeacherRegistrationDetailSerializer)
    def get(self, request, pk):
        return Response(TeacherRegistrationDetailSerializer(selectors.get_teacher_registration_or_404(request.user.school_id, pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        try:
            services.remove_teacher_registration(actor=request.user, pk=pk)
        except services.RegistrationRefused as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeacherRegistrationApproveView(APIView):
    """Adds the teacher, with the details as the school admin corrected them. They log in with what they chose on the form."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=OwnSchoolUserWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request, pk):
        registration = selectors.find_teacher_registration(request.user.school_id, pk)  # None when someone else just checked it: the service says so
        try:
            return _add_to_own_school(request, request.data, create=partial(services.approve_teacher_registration, pk=pk), registration=registration)
        except services.RegistrationRefused as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class OwnSchoolActivityView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(selectors.recent_events_of_school(request.user.school_id), many=True).data)


# ---------- account requests ----------
class SignupView(APIView):
    """A new school may apply. The application is stored apart from the users until the super admin answers."""

    authentication_classes = []
    permission_classes = [AllowAny]
    # Only asking for a code is limited per address, high enough for a shared connection. MAX_SIGNUPS_A_DAY stops a flood.
    throttle_classes = [SignupCodeThrottle]

    @extend_schema(request=SignupSerializer, responses={201: None, 202: None, 400: None, 409: None, 429: None, 503: None})
    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            active = services.register_client(**serializer.validated_data)
        except (services.EmailTaken, services.SchoolTaken):
            return Response({"detail": "That username or school was just taken. Choose another."}, status=status.HTTP_400_BAD_REQUEST)
        except services.SignupsFull:
            return Response({"detail": "We cannot take more sign-ups today. Try again tomorrow or contact us."}, status=status.HTTP_409_CONFLICT)
        except services.EmailUsed:
            return Response({"detail": "This school email already has an account. Log in, or write to info@letsinnovations.com."}, status=status.HTTP_400_BAD_REQUEST)
        except services.CodeWait as e:
            return Response({"detail": str(e)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except services.WrongCode:
            return Response({"detail": "That code is wrong or has expired. Check the latest email, or send a new code."}, status=status.HTTP_400_BAD_REQUEST)
        except services.MailFailed:
            return Response({"detail": "We could not send the code. Try again later, or write to info@letsinnovations.com."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if active is None:
            return Response({"detail": "We sent a code to the school email.", "code_sent": True}, status=status.HTTP_202_ACCEPTED)
        return Response({"detail": "Account ready." if active else "Request sent.", "active": active}, status=status.HTTP_201_CREATED)


class SignupRequestListView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=SignupRequestSerializer(many=True))
    def get(self, request):
        services.purge_stale_signups()
        return Response(SignupRequestSerializer(selectors.pending_signups(), many=True).data)


class SignupRequestApproveView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses={200: SchoolUserSerializer, 400: None, 404: None})
    def post(self, request, pk):
        signup = selectors.get_signup_or_404(pk)
        try:
            user = services.approve_signup(actor=request.user, signup=signup)
        except services.EmailTaken:
            return Response({"detail": "That email or username now belongs to another user. Deny this request."}, status=status.HTTP_400_BAD_REQUEST)
        except services.SchoolTaken:
            return Response({"detail": "A school with this name already exists. Deny this request."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(SchoolUserSerializer(user).data)


class SignupRequestDenyView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses={204: None, 404: None})
    def delete(self, request, pk):
        services.deny_signup(actor=request.user, signup=selectors.get_signup_or_404(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- own password ----------
class PasswordChangeView(APIView):
    """A signed-in user picks a new password, when they want to. They type the current one first."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=PasswordChangeSerializer, responses={200: MeSerializer, 400: None, 429: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["current_password"]):
            return Response({"current_password": ["Enter your current password."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            services.change_own_password(user=user, password=serializer.validated_data["password"])
        except DjangoValidationError as e:
            return Response({"password": list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        except services.SamePassword:
            return Response({"password": ["Choose a password you have not used before."]}, status=status.HTTP_400_BAD_REQUEST)
        access, refresh = services.issue_tokens(user)  # the old sessions were ended, so start a fresh one
        response = Response(MeSerializer(user).data)
        set_auth_cookies(response, access, refresh)
        return response


def _set_password(request, user):
    serializer = PasswordSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    services.reset_user_password(actor=request.user, user=user, password=serializer.validated_data["password"])
    return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolUserPasswordView(APIView):
    """Super admin types a new password for a school user."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(request=PasswordSerializer, responses={204: None})
    def post(self, request, pk):
        return _set_password(request, selectors.get_school_user_or_404(pk))
