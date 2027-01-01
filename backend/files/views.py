from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import roles

from . import selectors, services
from .serializers import FileSerializer, LibrarySerializer, MoveSerializer, UploadSerializer


class IsSchoolStaff(BasePermission):
    """School admin, registrar, cashier or teacher of a school. The school always comes from the account, never the request."""

    message = "School files are for school staff."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                    and user.groups.filter(name__in=roles.STAFF_ROLES).exists())


def _context(user):
    return {"user_id": user.pk, "is_admin": user.groups.filter(name=roles.SCHOOL_ADMIN).exists()}


class FilesView(APIView):
    permission_classes = [IsSchoolStaff]
    parser_classes = [MultiPartParser]

    @extend_schema(responses=LibrarySerializer)
    def get(self, request):
        school_id = request.user.school_id
        allowed = selectors.open_folders(request.user)
        return Response({
            "folders": [{"name": name, "open": name in allowed} for name in selectors.Folder.values], "year_started": selectors.year_started(school_id),
            "files": FileSerializer(selectors.files_for(request.user), many=True, context=_context(request.user)).data,
            "used_bytes": selectors.used_bytes(school_id), "max_bytes": services.MAX_SCHOOL_BYTES, "max_file_bytes": services.MAX_FILE_BYTES,
        })

    @extend_schema(request={"multipart/form-data": UploadSerializer}, responses={201: FileSerializer})
    def post(self, request):
        # Refused before the body is read, so an oversized upload is never written to the server.
        if int(request.META.get("CONTENT_LENGTH") or 0) > services.MAX_FILE_BYTES + 64 * 1024:
            raise ValidationError({"file": "The file is larger than 5 MB."})
        serializer = UploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        file = services.upload_file(actor=request.user, upload=serializer.validated_data["file"], category=serializer.validated_data["category"])
        return Response(FileSerializer(file, context=_context(request.user)).data, status=status.HTTP_201_CREATED)


class FileView(APIView):
    permission_classes = [IsSchoolStaff]

    @extend_schema(request=MoveSerializer, responses=FileSerializer)
    def patch(self, request, pk):
        file = get_object_or_404(selectors.files_for(request.user), pk=pk)
        serializer = MoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        file = services.move_file(actor=request.user, file=file, category=serializer.validated_data["category"])
        return Response(FileSerializer(file, context=_context(request.user)).data)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, pk):
        services.remove_file(actor=request.user, file=get_object_or_404(selectors.files_for(request.user), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class FileDownloadView(APIView):
    permission_classes = [IsSchoolStaff]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request, pk):
        file = get_object_or_404(selectors.files_for(request.user), pk=pk)
        # Always saved, never shown in the site, whatever the file claims to be.
        response = HttpResponse(bytes(file.data), content_type="application/octet-stream")
        response["Content-Disposition"] = content_disposition_header(True, file.name)
        return response
