from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSuperAdmin

from . import selectors, services
from .serializers import (
    AnnouncementEditSerializer,
    AnnouncementSerializer,
    AnnouncementWriteSerializer,
    NoticeSerializer,
    SchoolReadersSerializer,
)


class IsStaffOfASchool(BasePermission):
    """The office staff of either product. Students, parents, payers and employees get no announcements."""

    message = "Announcements are for school staff."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                    and user.groups.filter(name__in=selectors.STAFF_ROLES).exists())


def _list():
    return Response(AnnouncementSerializer(selectors.announcements_with_reads(), many=True).data)


class AnnouncementsView(APIView):
    """Every change answers with the new list, so the page never shows an old count."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=AnnouncementSerializer(many=True))
    def get(self, request):
        return _list()

    @extend_schema(request=AnnouncementWriteSerializer, responses={201: AnnouncementSerializer(many=True)})
    def post(self, request):
        serializer = AnnouncementWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.post(actor=request.user, **serializer.validated_data)
        response = _list()
        response.status_code = status.HTTP_201_CREATED
        return response


class AnnouncementView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=AnnouncementEditSerializer, responses=AnnouncementSerializer(many=True))
    def put(self, request, pk):
        announcement = selectors.announcement_or_404(pk)
        serializer = AnnouncementEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.edit(announcement, actor=request.user, **serializer.validated_data)
        return _list()

    @extend_schema(responses=AnnouncementSerializer(many=True))
    def delete(self, request, pk):
        services.delete(selectors.announcement_or_404(pk), actor=request.user)
        return _list()


class AnnouncementEndView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses=AnnouncementSerializer(many=True))
    def post(self, request, pk):
        services.end(selectors.announcement_or_404(pk), actor=request.user)
        return _list()


class AnnouncementReadersView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(responses=SchoolReadersSerializer(many=True))
    def get(self, request, pk):
        return Response(SchoolReadersSerializer(selectors.readers_by_school(selectors.announcement_or_404(pk)), many=True).data)


class NoticesView(APIView):
    """The announcements that show now, for the bell of the person who asks."""

    permission_classes = [IsStaffOfASchool]

    @extend_schema(responses=NoticeSerializer(many=True))
    def get(self, request):
        return Response(NoticeSerializer(selectors.notices_for(request.user), many=True).data)


class NoticeReadView(APIView):
    permission_classes = [IsStaffOfASchool]

    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        services.mark_read(selectors.announcement_or_404(pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
