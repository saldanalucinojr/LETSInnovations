from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSchoolAdmin, IsSuperAdmin

from . import selectors, services
from .serializers import (
    AnnouncementEditSerializer,
    AnnouncementSerializer,
    AnnouncementWriteSerializer,
    NoticeSerializer,
    SchoolAnnouncementEditSerializer,
    SchoolAnnouncementSerializer,
    SchoolAnnouncementWriteSerializer,
    SchoolNoticeSerializer,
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


# ---------- a school's own announcements ----------
class IsReaderInASchool(BasePermission):
    """Everyone a school admin can write to. The school admin reads them on their own page."""

    message = "School announcements are for the people of a school."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                    and user.groups.filter(name__in=selectors.READER_ROLES).exists())


def _school_list(request, code=status.HTTP_200_OK):
    return Response(SchoolAnnouncementSerializer(selectors.announcements_of(request.user.school), many=True).data, status=code)


class SchoolAnnouncementsView(APIView):
    """The school always comes from the account. Every change answers with the new list."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolAnnouncementSerializer(many=True))
    def get(self, request):
        return _school_list(request)

    @extend_schema(request=SchoolAnnouncementWriteSerializer, responses={201: SchoolAnnouncementSerializer(many=True)})
    def post(self, request):
        serializer = SchoolAnnouncementWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.post_to_school(actor=request.user, **serializer.validated_data)
        return _school_list(request, status.HTTP_201_CREATED)


class SchoolAnnouncementView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SchoolAnnouncementEditSerializer, responses=SchoolAnnouncementSerializer(many=True))
    def put(self, request, pk):
        announcement = selectors.school_announcement_or_404(request.user.school, pk)
        serializer = SchoolAnnouncementEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.edit(announcement, actor=request.user, **serializer.validated_data)
        return _school_list(request)

    @extend_schema(responses=SchoolAnnouncementSerializer(many=True))
    def delete(self, request, pk):
        services.delete(selectors.school_announcement_or_404(request.user.school, pk), actor=request.user)
        return _school_list(request)


class SchoolAnnouncementEndView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=None, responses=SchoolAnnouncementSerializer(many=True))
    def post(self, request, pk):
        services.end(selectors.school_announcement_or_404(request.user.school, pk), actor=request.user)
        return _school_list(request)


class SchoolNoticesView(APIView):
    """What the school announced to the group of the person who asks. The bell asks for what shows now, their page for the past too."""

    permission_classes = [IsReaderInASchool]

    @extend_schema(parameters=[OpenApiParameter("past", OpenApiTypes.BOOL, description="Also the ones of this school year that no longer show.")],
                   responses=SchoolNoticeSerializer(many=True))
    def get(self, request):
        return Response(SchoolNoticeSerializer(selectors.school_announcements_for(request.user, past="past" in request.query_params), many=True).data)


class SchoolNoticeReadView(APIView):
    permission_classes = [IsReaderInASchool]

    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        services.mark_read(get_object_or_404(selectors.school_announcements_for(request.user, past=True), pk=pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
