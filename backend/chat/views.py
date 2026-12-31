from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import selectors, services
from .serializers import MessageSerializer, MessageWriteSerializer, ReadSerializer, UnreadSerializer


class IsSchoolStaffChatter(BasePermission):
    """School admin, teacher, registrar or cashier of a school. The school always comes from the account, never the request."""

    message = "The staff chat is for school staff."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and not user.is_superuser and user.school_id
                    and user.groups.filter(name__in=services.CHAT_ROLES).exists())


class MessagesView(APIView):
    permission_classes = [IsSchoolStaffChatter]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    @extend_schema(responses=MessageSerializer(many=True))
    def get(self, request):
        return Response(MessageSerializer(selectors.latest_messages(request.user.school_id), many=True, context={"user_id": request.user.pk}).data)

    @extend_schema(request=MessageWriteSerializer, responses={201: MessageSerializer})
    def post(self, request):
        serializer = MessageWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = services.post_message(actor=request.user, **serializer.validated_data)
        return Response(MessageSerializer(message, context={"user_id": request.user.pk}).data, status=status.HTTP_201_CREATED)


class UnreadView(APIView):
    """For the bell: what colleagues wrote since this person last read the chat."""

    permission_classes = [IsSchoolStaffChatter]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    @extend_schema(responses=UnreadSerializer)
    def get(self, request):
        return Response(UnreadSerializer(selectors.unread_for(request.user)).data)


class ReadView(APIView):
    permission_classes = [IsSchoolStaffChatter]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    @extend_schema(request=ReadSerializer, responses={204: None})
    def post(self, request):
        serializer = ReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.mark_read(actor=request.user, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)
