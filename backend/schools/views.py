from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSuperAdmin

from . import selectors, services
from .serializers import SchoolCreateSerializer, SchoolSerializer, SchoolStatusSerializer


class SchoolListCreateView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=SchoolSerializer(many=True))
    def get(self, request):
        return Response(SchoolSerializer(selectors.list_schools(), many=True).data)

    @extend_schema(request=SchoolCreateSerializer, responses={201: SchoolSerializer})
    def post(self, request):
        serializer = SchoolCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        school = services.create_school(actor=request.user, **serializer.validated_data)
        return Response(SchoolSerializer(school).data, status=status.HTTP_201_CREATED)


class SchoolDetailView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=SchoolStatusSerializer, responses=SchoolSerializer)
    def patch(self, request, pk):
        school = selectors.find_school(pk)
        if school is None:
            return Response({"detail": "School not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SchoolStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_school_status(actor=request.user, school=school, status=serializer.validated_data["status"])
        return Response(SchoolSerializer(school).data)
