import logging
import sys
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import DailyCount, SiteVisit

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

# Search engines and link previews that run scripts are not people.
ROBOTS = ("bot", "crawl", "spider", "preview", "facebookexternalhit")


def visit(*, page, address, browser):
    """One view of a public page. Only a code made from the day, the address and the browser is kept, so a person cannot be followed to the next day."""
    if any(word in browser.lower() for word in ROBOTS):
        return
    today = timezone.localdate()
    visitor = salted_hmac("insights.visit", f"{today}|{address}|{browser}", algorithm="sha256").hexdigest()
    with transaction.atomic():
        row, new = SiteVisit.objects.get_or_create(date=today, visitor=visitor, page=page)
        SiteVisit.objects.filter(pk=row.pk).update(views=F("views") + 1)
        if new:
            SiteVisit.objects.filter(date__lt=today - timedelta(days=SiteVisit.KEEP_DAYS)).delete()
