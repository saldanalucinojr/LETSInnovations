from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSuperAdmin

from . import selectors, services
from .serializers import SchoolCreateSerializer, SchoolSerializer, SchoolUpdateSerializer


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
