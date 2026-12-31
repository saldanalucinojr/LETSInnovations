from django.utils import timezone
from rest_framework import serializers

from .models import Announcement

FIELDS = ["id", "kind", "title", "message", "important", "starts_at", "ends_at", "posted_at"]


class NoticeSerializer(serializers.ModelSerializer):
    """What the staff see."""

    read = serializers.BooleanField()

    class Meta:
        model = Announcement
        fields = [*FIELDS, "read"]


class AnnouncementSerializer(serializers.ModelSerializer):
    """What the super admin sees."""

    showing = serializers.BooleanField()
    read_count = serializers.IntegerField()
    staff_count = serializers.IntegerField()

    class Meta:
        model = Announcement
        fields = [*FIELDS, "show_until", "ended_at", "showing", "read_count", "staff_count"]


class AnnouncementWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["kind", "title", "message", "important", "starts_at", "ends_at", "show_until"]

    def validate(self, data):
        if data["show_until"] < timezone.localdate():
            raise serializers.ValidationError({"show_until": "Choose today or a later day to show it until."})
        if data["kind"] != Announcement.Kind.MAINTENANCE:
            return {**data, "starts_at": None, "ends_at": None}
        starts, ends = data.get("starts_at"), data.get("ends_at")
        if not starts or not ends:
            raise serializers.ValidationError({"starts_at": "Enter when the maintenance starts and ends."})
        if ends <= starts:
            raise serializers.ValidationError({"ends_at": "The maintenance must end after it starts."})
        if data["show_until"] < timezone.localdate(starts):
            raise serializers.ValidationError({"show_until": "It would disappear before the maintenance starts. Choose a later day."})
        return data


class AnnouncementEditSerializer(AnnouncementWriteSerializer):
    notify_again = serializers.BooleanField(default=False)  # unread again for everyone

    class Meta(AnnouncementWriteSerializer.Meta):
        fields = [*AnnouncementWriteSerializer.Meta.fields, "notify_again"]


class SchoolReadersSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    product = serializers.CharField()
    read = serializers.IntegerField()
    staff = serializers.IntegerField()
