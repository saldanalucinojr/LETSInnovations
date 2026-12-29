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


# OpenStreetMap gives the region as the "state" of some cities. A region is not a province, so it is left for the person to fill in.
PH_REGIONS = {"ilocos region", "cagayan valley", "central luzon", "calabarzon", "mimaropa", "bicol region", "western visayas", "central visayas",
              "eastern visayas", "zamboanga peninsula", "northern mindanao", "davao region", "soccsksargen", "caraga", "bangsamoro",
              "cordillera administrative region", "negros island region"}


def address_parts(found):
    """One Geoapify result as the four boxes of the form. A box it cannot fill comes back empty."""
    barangay = next((found[k] for k in ("quarter", "suburb", "village") if found.get(k, "").startswith("Barangay ")), None)
    province = found.get("state", "")
    return {
        "label": found["formatted"],
        "street": " ".join(found[k] for k in ("housenumber", "street") if found.get(k)),
        "barangay": barangay or next((found[k] for k in ("suburb", "village", "quarter", "neighbourhood") if found.get(k)), ""),
        "city": next((found[k] for k in ("city", "town", "municipality") if found.get(k)), ""),
        "province": "" if province.lower() in PH_REGIONS else province,
    }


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
    return [address_parts(r) for r in results if r.get("formatted")]
