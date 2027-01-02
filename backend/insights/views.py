from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSuperAdmin
from accounts.throttles import VisitThrottle

from . import selectors, services
from .serializers import (
    AnalyticsReportSerializer,
    DatabaseHealthSerializer,
    DatabaseReportSerializer,
    PeriodSerializer,
    SchoolsReportSerializer,
    UsersReportSerializer,
    VisitSerializer,
    VisitsReportSerializer,
)


def _asked(request):
    serializer = PeriodSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class SchoolsReportView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(parameters=[PeriodSerializer], responses=SchoolsReportSerializer)
    def get(self, request):
        return Response(SchoolsReportSerializer(selectors.schools_report(**_asked(request))).data)


class UsersReportView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(parameters=[PeriodSerializer], responses=UsersReportSerializer)
    def get(self, request):
        return Response(UsersReportSerializer(selectors.users_report(**_asked(request))).data)


class AnalyticsReportView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(parameters=[PeriodSerializer], responses=AnalyticsReportSerializer)
    def get(self, request):
        return Response(AnalyticsReportSerializer(selectors.analytics_report(**_asked(request))).data)


class DatabaseReportView(APIView):
    """The present, so it takes no dates."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(parameters=[PeriodSerializer], responses=DatabaseReportSerializer)
    def get(self, request):
        return Response(DatabaseReportSerializer(selectors.database_report(_asked(request)["product"])).data)


class DatabaseHealthView(APIView):
    """What the bell checks: is the database nearly full, or about to expire."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=DatabaseHealthSerializer)
    def get(self, request):
        return Response(DatabaseHealthSerializer(selectors.database_health()).data)


class VisitView(APIView):
    """A public page reports that it was opened. Open to everyone, and it answers nothing."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [VisitThrottle]

    @extend_schema(request=VisitSerializer, responses={204: None})
    def post(self, request):
        serializer = VisitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.visit(**serializer.validated_data, address=VisitThrottle().get_ident(request), browser=request.META.get("HTTP_USER_AGENT", ""))
        return Response(status=204)


class VisitsReportView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=VisitsReportSerializer)
    def get(self, request):
        return Response(VisitsReportSerializer(selectors.visits()).data)
