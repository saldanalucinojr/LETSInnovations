from django.conf import settings
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError

from . import selectors, services
from schools import selectors as school_selectors
from schools.serializers import SchoolSerializer

from .permissions import IsSchoolAdmin, IsSuperAdmin
from .serializers import (
    AuditEventSerializer,
    LoginSerializer,
    MeSerializer,
    OwnSchoolUserWriteSerializer,
    PasswordResetSerializer,
    PasswordSetupSerializer,
    SchoolUserSerializer,
    SchoolUserWriteSerializer,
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
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: MeSerializer, 401: None, 403: None, 429: None})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = services.login_dashboard_user(**serializer.validated_data)
        except services.InvalidCredentials:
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
            actor=request.user, name=data["name"], email=data["email"], school=data["school"], role=data["role"],
            password=data.get("password"),
        )
        return Response(SchoolUserSerializer(selectors.get_school_user_or_404(user.pk)).data, status=status.HTTP_201_CREATED)


class SchoolUserDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=SchoolUserWriteSerializer, responses=SchoolUserSerializer)
    def patch(self, request, pk):
        user = selectors.get_school_user_or_404(pk)
        serializer = SchoolUserWriteSerializer(data=request.data, partial=True, context={"user_id": user.pk})
        serializer.is_valid(raise_exception=True)
        services.update_school_user(actor=request.user, user=user, data=serializer.validated_data)
        return Response(SchoolUserSerializer(selectors.get_school_user_or_404(pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.delete_school_user(actor=request.user, user=selectors.get_school_user_or_404(pk))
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


class OwnSchoolUsersView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolUserSerializer(many=True))
    def get(self, request):
        return Response(SchoolUserSerializer(selectors.users_of_school(request.user.school_id), many=True).data)

    @extend_schema(request=OwnSchoolUserWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request):
        serializer = OwnSchoolUserWriteSerializer(data=request.data, context={"creating": True})
        serializer.is_valid(raise_exception=True)
        user = services.create_user_in_own_school(actor=request.user, **serializer.validated_data)
        return Response(
            SchoolUserSerializer(selectors.get_user_of_school_or_404(request.user.school_id, user.pk)).data,
            status=status.HTTP_201_CREATED,
        )


class OwnSchoolUserDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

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


class OwnSchoolActivityView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(selectors.recent_events_of_school(request.user.school_id), many=True).data)


# ---------- password setup ----------
@method_decorator(csrf_protect, name="dispatch")
class PasswordSetupView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "setup"

    @extend_schema(request=PasswordSetupSerializer, responses={204: None, 400: None, 429: None})
    def post(self, request):
        serializer = PasswordSetupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            services.set_password_from_link(**serializer.validated_data)
        except services.InvalidSetupLink:
            return Response(
                {"detail": "This link is invalid or has expired. Ask your school admin for a new one."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DjangoValidationError as e:
            return Response({"password": list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _setup_link_response(request, user):
    try:
        uid, token = services.create_setup_link(actor=request.user, user=user)
    except services.NotInvited:
        return Response(
            {"detail": "Setup links are only for invited users. This user has already set a password."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    base = settings.FRONTEND_URL.rstrip("/") + "/" if settings.FRONTEND_URL else request.build_absolute_uri("/")
    # The token sits after # so it never reaches server logs or Referer headers.
    return Response({"url": f"{base}setup.html#uid={uid}&token={token}"})


class SchoolUserSetupLinkView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses={200: None, 400: None})
    def post(self, request, pk):
        return _setup_link_response(request, selectors.get_school_user_or_404(pk))


class OwnSchoolUserSetupLinkView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=None, responses={200: None, 400: None})
    def post(self, request, pk):
        return _setup_link_response(request, selectors.get_user_of_school_or_404(request.user.school_id, pk))


class SchoolUserPasswordView(APIView):
    """Super admin sets a new password for any school user."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(request=PasswordResetSerializer, responses={204: None, 400: None})
    def post(self, request, pk):
        user = selectors.get_school_user_or_404(pk)
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            services.reset_user_password(actor=request.user, user=user, password=serializer.validated_data["password"])
        except DjangoValidationError as e:
            return Response({"password": list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
