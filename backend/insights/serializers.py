from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from schools.models import School

from .models import SiteVisit


class PeriodSerializer(serializers.Serializer):
    """What the report is about. Without dates: the last 30 days."""

    MAX_DAYS = 1096

    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    product = serializers.ChoiceField(choices=School.Product.choices, required=False, allow_blank=True, default="")

    def validate(self, data):
        end = data.get("end") or timezone.localdate()
        start = data.get("start") or end - timedelta(days=29)
        if start > end:
            raise serializers.ValidationError({"detail": "The From date is after the To date."})
        if (end - start).days > self.MAX_DAYS:
            raise serializers.ValidationError({"detail": "Choose a period of 3 years or less."})
        return {"period": (start, end), "product": data["product"]}


class PointSerializer(serializers.Serializer):
    start = serializers.DateField()
    count = serializers.IntegerField()


class SeriesSerializer(serializers.Serializer):
    name = serializers.CharField()
    points = PointSerializer(many=True)


class TrendsSerializer(serializers.Serializer):
    unit = serializers.CharField()
    series = SeriesSerializer(many=True)


class NamedCountSerializer(serializers.Serializer):
    name = serializers.CharField()
    count = serializers.IntegerField()


class SchoolCountSerializer(NamedCountSerializer):
    id = serializers.IntegerField()


class SchoolLineSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    product = serializers.CharField()
    plan = serializers.CharField()
    status = serializers.CharField()
    trial_days_left = serializers.IntegerField(allow_null=True)
    users = serializers.IntegerField()
    students = serializers.IntegerField()
    receipts = serializers.IntegerField()
    last_active = serializers.DateTimeField(allow_null=True)
    backed_up_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()


class SchoolsReportSerializer(serializers.Serializer):
    schools = SchoolLineSerializer(many=True)
    trends = TrendsSerializer()


class InactiveStaffSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    role = serializers.CharField()
    school = serializers.CharField()
    last_active = serializers.DateTimeField(allow_null=True)


class UsersReportSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    active_7 = serializers.IntegerField()
    active_30 = serializers.IntegerField()
    quiet = serializers.IntegerField()
    never = serializers.IntegerField()
    roles = NamedCountSerializer(many=True)
    schools = SchoolCountSerializer(many=True)
    products = NamedCountSerializer(many=True)
    inactive_staff = InactiveStaffSerializer(many=True)
    trends = TrendsSerializer()


class ErrorLineSerializer(serializers.Serializer):
    day = serializers.DateField()
    address = serializers.CharField()
    error = serializers.CharField()
    count = serializers.IntegerField()


class AnalyticsReportSerializer(serializers.Serializer):
    totals = serializers.DictField(child=serializers.IntegerField())
    logins = SchoolCountSerializer(many=True)
    errors = ErrorLineSerializer(many=True)
    trends = TrendsSerializer()


class DatabaseHealthSerializer(serializers.Serializer):
    size = serializers.IntegerField()  # bytes, as every size here
    limit = serializers.IntegerField()
    percent = serializers.FloatField()
    expires_on = serializers.DateField(allow_null=True)
    days_left = serializers.IntegerField(allow_null=True)
    nearly_full = serializers.BooleanField()
    expires_soon = serializers.BooleanField()


class TableSizeSerializer(serializers.Serializer):
    name = serializers.CharField()
    size = serializers.IntegerField()
    rows = serializers.IntegerField()  # PostgreSQL's estimate


class SchoolSpaceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    product = serializers.CharField()
    trashed = serializers.BooleanField()
    records = serializers.IntegerField()
    files = serializers.IntegerField()


class DatabaseReportSerializer(DatabaseHealthSerializer):
    records = serializers.IntegerField()
    files = serializers.IntegerField()
    demo = serializers.IntegerField()
    system = serializers.IntegerField()
    tables = TableSizeSerializer(many=True)
    schools = SchoolSpaceSerializer(many=True)


class VisitSerializer(serializers.Serializer):
    page = serializers.ChoiceField(choices=SiteVisit.Page.choices)


class VisitDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    visitors = serializers.IntegerField()
    views = serializers.IntegerField()


class VisitPageSerializer(serializers.Serializer):
    name = serializers.CharField()
    visitors = serializers.IntegerField()
    views = serializers.IntegerField()


class VisitsReportSerializer(serializers.Serializer):
    days = VisitDaySerializer(many=True)
    pages = VisitPageSerializer(many=True)
