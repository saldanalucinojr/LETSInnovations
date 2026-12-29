import json
import logging
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

from .models import School, SchoolLogo

logger = logging.getLogger(__name__)


def list_schools():
    return School.objects.all()


def find_school(school_id):
    return School.objects.filter(pk=school_id).first()


def school_name_taken(name):
    return School.objects.filter(name__iexact=name).exists()


def logo_of(school_id):
    return SchoolLogo.objects.filter(school_id=school_id).first()


def address_suggestions(text):
    """Philippine addresses matching what was typed, from Geoapify. Empty without a key or when it cannot be reached."""
    if not settings.GEOAPIFY_API_KEY or len(text) < 3:
        return []
    query = urlencode({"text": text, "filter": "countrycode:ph", "format": "json", "limit": 5, "apiKey": settings.GEOAPIFY_API_KEY})
    try:
        with urlopen(f"https://api.geoapify.com/v1/geocode/autocomplete?{query}", timeout=4) as response:
            results = json.load(response)["results"]
    except (OSError, ValueError, KeyError):
        logger.warning("Address suggestions are unavailable.")  # the error text could carry the key
        return []
    return [r["formatted"][:300] for r in results if r.get("formatted")]
