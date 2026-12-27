from django.db.models import Sum

from .models import SchoolFile


def files_of(school_id):
    """Newest first, without the bytes."""
    return SchoolFile.objects.filter(school_id=school_id).defer("data").order_by("-id")


def used_bytes(school_id):
    return SchoolFile.objects.filter(school_id=school_id).aggregate(used=Sum("size"))["used"] or 0
