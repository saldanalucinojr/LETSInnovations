from django.http import FileResponse, HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts import roles
from accounts.permissions import IsSuperAdmin

from . import backup, selectors, services
from .serializers import EraseSerializer, LogoSerializer, OwnPasswordSerializer, PlanPriceSerializer, RestoredSerializer, SchoolCreateSerializer, SchoolSerializer, SchoolUpdateSerializer


def _school_or_404(pk, trashed=True):
    """trashed=False refuses a school in the Trash: it must be brought back before anything about it changes."""
    school = selectors.find_school(pk)
    if school is None:
        raise NotFound("School not found.")
    if school.deleted_at and not trashed:
        raise ValidationError({"detail": f"{school.name} is in the Trash. Restore it first."})
    return school


def _logo_response(school_id):
    logo = selectors.logo_of(school_id)
    if logo is None:
        return HttpResponse(status=204)
    return HttpResponse(bytes(logo.data), content_type=logo.content_type)


def _logo_from(request):
    # Refused before the body is read, so an oversized upload is never written to the server.
    if int(request.META.get("CONTENT_LENGTH") or 0) > services.MAX_LOGO_BYTES + 64 * 1024:
        raise ValidationError({"file": "The logo is larger than 1 MB."})
    serializer = LogoSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data["file"]


class SchoolsSeenView(APIView):
    """The super admin has looked at the schools that registered by themselves."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        services.mark_seen()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolListCreateView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=SchoolSerializer(many=True))
    def get(self, request):
        return Response(SchoolSerializer(selectors.list_schools(), many=True).data)

    @extend_schema(request=SchoolCreateSerializer, responses={201: SchoolSerializer})
    def post(self, request):
        serializer = SchoolCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        admin = None
        if "login" in data:
            admin = {"name": data.pop("admin_name"), "email": data.pop("login"), "password": data.pop("password"),
                     **{k: data.pop(k) for k in ("first_name", "middle_name", "last_name")}}
        school = services.create_school_with_admin(actor=request.user, admin=admin, **data)
        return Response(SchoolSerializer(school).data, status=status.HTTP_201_CREATED)


class SchoolDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=SchoolUpdateSerializer, responses=SchoolSerializer)
    def patch(self, request, pk):
        school = _school_or_404(pk, trashed=False)
        serializer = SchoolUpdateSerializer(data=request.data, context={"school": school})
        serializer.is_valid(raise_exception=True)
        services.update_school(actor=request.user, school=school, data=dict(serializer.validated_data))
        return Response(SchoolSerializer(school).data)


class PlanPricesView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=PlanPriceSerializer(many=True))
    def get(self, request):
        return Response(PlanPriceSerializer(selectors.plan_prices(), many=True).data)


class PlanPriceView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=PlanPriceSerializer(partial=True), responses=PlanPriceSerializer)
    def patch(self, request, pk):
        plan_price = selectors.find_plan_price(pk)
        if plan_price is None:
            raise NotFound("Plan not found.")
        serializer = PlanPriceSerializer(plan_price, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.update_plan_price(actor=request.user, plan_price=plan_price, data=dict(serializer.validated_data))
        return Response(PlanPriceSerializer(plan_price).data)


class SchoolLogoView(APIView):
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request, pk):
        return _logo_response(_school_or_404(pk).pk)

    @extend_schema(request={"multipart/form-data": LogoSerializer}, responses={204: None})
    def post(self, request, pk):
        school = _school_or_404(pk, trashed=False)
        services.set_logo(actor=request.user, school=school, upload=_logo_from(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolTrashView(APIView):
    """POST moves the school to the Trash; DELETE brings it back."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses=SchoolSerializer)
    def post(self, request, pk):
        return Response(SchoolSerializer(services.trash_school(actor=request.user, school=_school_or_404(pk))).data)

    @extend_schema(responses=SchoolSerializer)
    def delete(self, request, pk):
        return Response(SchoolSerializer(services.untrash_school(actor=request.user, school=_school_or_404(pk))).data)


class SchoolBackupView(APIView):
    permission_classes = [IsSuperAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=OwnPasswordSerializer, responses=OpenApiTypes.BINARY)
    def post(self, request, pk):
        school = _school_or_404(pk)
        OwnPasswordSerializer(data=request.data, context={"user": request.user}).is_valid(raise_exception=True)
        name = f"{school.slug}-{timezone.localdate()}.zip"
        return FileResponse(backup.make_backup(actor=request.user, school=school), as_attachment=True, filename=name, content_type="application/zip")


class SchoolEraseView(APIView):
    permission_classes = [IsSuperAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=EraseSerializer, responses={204: None})
    def post(self, request, pk):
        school = _school_or_404(pk)
        serializer = EraseSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        services.erase_school(actor=request.user, school=school, name=serializer.validated_data["name"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolRestoreView(APIView):
    """Bring back a school that was deleted forever, from its backup file."""

    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser]

    @extend_schema(request={"multipart/form-data": LogoSerializer}, responses={201: RestoredSerializer})
    def post(self, request):
        serializer = LogoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        done = backup.restore(actor=request.user, upload=serializer.validated_data["file"])
        return Response(RestoredSerializer(done).data, status=status.HTTP_201_CREATED)


class IsSchoolMemberReadAdminWrite(BasePermission):
    """Everyone in a school sees its logo; only its school admin changes it. The school comes from the account."""

    message = "Only the school admin can change the school logo."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id):
            return False
        return request.method in SAFE_METHODS or user.groups.filter(name=roles.SCHOOL_ADMIN).exists()


class LogoView(APIView):
    permission_classes = [IsSchoolMemberReadAdminWrite]
    parser_classes = [MultiPartParser]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request):
        return _logo_response(request.user.school_id)

    @extend_schema(request={"multipart/form-data": LogoSerializer}, responses={204: None})
    def post(self, request):
        services.set_logo(actor=request.user, upload=_logo_from(request))
        return Response(status=status.HTTP_204_NO_CONTENT)
