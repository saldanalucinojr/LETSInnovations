from django.utils import timezone
from rest_framework import serializers

from .models import Announcement, SchoolAnnouncement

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


class LastDayMixin:
    def validate_show_until(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError("Choose today or a later day to show it until.")
        return value


class AnnouncementWriteSerializer(LastDayMixin, serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["kind", "title", "message", "important", "starts_at", "ends_at", "show_until"]

    def validate(self, data):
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


# ---------- a school's own announcements ----------
SCHOOL_FIELDS = ["id", "kind", "title", "message", "important", "first_day", "last_day", "start_time", "end_time", "posted_at", "showing"]
GROUP_FIELDS = ["for_teachers", "for_office", "for_students", "for_parents"]


class SchoolNoticeSerializer(serializers.ModelSerializer):
    """What the people of the school see."""

    showing = serializers.BooleanField()
    read = serializers.BooleanField()

    class Meta:
        model = SchoolAnnouncement
        fields = [*SCHOOL_FIELDS, "read"]


class GroupReadersSerializer(serializers.Serializer):
    name = serializers.CharField()
    read = serializers.IntegerField()
    people = serializers.IntegerField()


class SchoolAnnouncementSerializer(serializers.ModelSerializer):
    """What the school admin sees."""

    showing = serializers.BooleanField()
    readers = GroupReadersSerializer(many=True)

    class Meta:
        model = SchoolAnnouncement
        fields = [*SCHOOL_FIELDS, *GROUP_FIELDS, "show_until", "ended_at", "readers"]


class SchoolAnnouncementWriteSerializer(LastDayMixin, serializers.ModelSerializer):
    class Meta:
        model = SchoolAnnouncement
        fields = ["kind", "title", "message", "important", *GROUP_FIELDS, "first_day", "last_day", "start_time", "end_time", "show_until"]

    def validate(self, data):
        # Every field is written each time, so an edit never keeps something the form no longer shows.
        data = {**data, **{f: data.get(f, False) for f in ("important", *GROUP_FIELDS)}}
        if not any(data[f] for f in GROUP_FIELDS):
            raise serializers.ValidationError({"for_teachers": "Choose at least one group to send it to."})
        when = {f: data.get(f) for f in ("first_day", "last_day", "start_time", "end_time")}
        is_event = data["kind"] == SchoolAnnouncement.Kind.EVENT
        if not is_event:
            when["start_time"] = when["end_time"] = None
        if not is_event and data["kind"] != SchoolAnnouncement.Kind.NO_CLASSES:
            when["first_day"] = when["last_day"] = None
            return {**data, **when}
        if not when["first_day"]:
            raise serializers.ValidationError({"first_day": "Enter the day of the event." if is_event else "Enter the day without classes."})
        when["last_day"] = when["last_day"] or when["first_day"]
        if when["last_day"] < when["first_day"]:
            raise serializers.ValidationError({"last_day": "The last day must not be before the first day."})
        if is_event and not when["start_time"]:
            raise serializers.ValidationError({"start_time": "Enter the time the event starts."})
        if when["end_time"] and when["first_day"] == when["last_day"] and when["end_time"] <= when["start_time"]:
            raise serializers.ValidationError({"end_time": "The event must end after it starts."})
        if data["show_until"] < when["first_day"]:
            raise serializers.ValidationError({"show_until": f"It would disappear before the {'event' if is_event else 'day without classes'}. Choose a later day."})
        return {**data, **when}


class SchoolAnnouncementEditSerializer(SchoolAnnouncementWriteSerializer):
    notify_again = serializers.BooleanField(default=False)  # unread again for everyone

    class Meta(SchoolAnnouncementWriteSerializer.Meta):
        fields = [*SchoolAnnouncementWriteSerializer.Meta.fields, "notify_again"]
