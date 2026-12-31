import logging
import sys
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.db.models import F
from django.utils import timezone

from .models import DailyCount

logger = logging.getLogger(__name__)


def count(kind, *, school=None, address="", error=""):
    """Add one to today's count. A count that fails is logged and dropped: it must never stop a log in or hide the real error."""
    today = timezone.localdate()
    try:
        with transaction.atomic():
            row, new = DailyCount.objects.get_or_create(date=today, kind=kind, school=school, address=address[:200], error=error[:80])
            DailyCount.objects.filter(pk=row.pk).update(count=F("count") + 1)
            if new:
                DailyCount.objects.filter(date__lt=today - timedelta(days=DailyCount.KEEP_DAYS)).delete()
    except DatabaseError:
        logger.exception("Could not add to the daily counts")


def count_error(sender, request=None, **kwargs):
    """Runs when a request ends in a server error. Keeps the address pattern and the type of error only: the message may hold personal data."""
    match = getattr(request, "resolver_match", None)
    kind = sys.exc_info()[0]
    count(DailyCount.Kind.ERROR, address=f"{request.method} /{match.route}" if match else "", error=kind.__name__ if kind else "")
