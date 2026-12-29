from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS, AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts import roles
from accounts.permissions import IsSuperAdmin

from . import selectors, services
from .serializers import AddressQuerySerializer, LogoSerializer, SchoolCreateSerializer, SchoolSerializer, SchoolUpdateSerializer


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
        school = selectors.find_school(pk)
        if school is None:
            return Response({"detail": "School not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SchoolUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "status" in data:
            services.set_school_status(actor=request.user, school=school, status=data["status"])
        if "plan" in data:
            services.set_school_plan(actor=request.user, school=school, plan=data["plan"])
        return Response(SchoolSerializer(school).data)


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
        logo = selectors.logo_of(request.user.school_id)
        if logo is None:
            return HttpResponse(status=204)
        return HttpResponse(bytes(logo.data), content_type=logo.content_type)

    @extend_schema(request={"multipart/form-data": LogoSerializer}, responses={204: None})
    def post(self, request):
        # Refused before the body is read, so an oversized upload is never written to the server.
        if int(request.META.get("CONTENT_LENGTH") or 0) > services.MAX_LOGO_BYTES + 64 * 1024:
            raise ValidationError({"file": "The logo is larger than 1 MB."})
        serializer = LogoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_logo(actor=request.user, upload=serializer.validated_data["file"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class AddressSuggestionsView(APIView):
    """Suggestions for the address box on school registration. The Geoapify key stays on the server."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "address"

    # POST, so the typed address (often a student's home) is not written into server logs with the URL.
    @extend_schema(request=AddressQuerySerializer, responses={200: serializers.ListSerializer(child=serializers.DictField(child=serializers.CharField())), 429: None})
    def post(self, request):
        serializer = AddressQuerySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(selectors.address_suggestions(serializer.validated_data["text"][:100]))
