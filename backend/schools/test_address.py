import io
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from schools.selectors import address_parts

URL = "/api/v1/address-suggestions/"


class AddressSuggestionTests(APITestCase):
    def setUp(self):
        cache.clear()  # the throttle counts across tests

    @override_settings(GEOAPIFY_API_KEY="")
    def test_no_key_means_no_suggestions_and_no_call(self):
        with patch("schools.selectors.urlopen") as call:
            self.assertEqual(self.client.post(URL, {"text": "Mabini"}, format="json").json(), [])
        call.assert_not_called()

    @override_settings(GEOAPIFY_API_KEY="test-key")
    def test_anyone_gets_philippine_addresses(self):
        answer = io.BytesIO(b'{"results": [{"formatted": "Mabini Street, Manila, Philippines", "street": "Mabini Street", "suburb": "Sampaloc", "quarter": "Barangay 410", "city": "Manila", "state": "Metro Manila"}, {}]}')
        with patch("schools.selectors.urlopen", return_value=answer) as call:
            self.assertEqual(self.client.post(URL, {"text": "Mabini"}, format="json").json(), [{"label": "Mabini Street, Manila, Philippines", "street": "Mabini Street", "barangay": "Barangay 410", "city": "Manila", "province": "Metro Manila"}])
        self.assertIn("countrycode%3Aph", call.call_args.args[0])

    def test_a_region_is_not_taken_for_a_province(self):
        parts = address_parts({"formatted": "x", "housenumber": "11", "street": "Rizal Street", "suburb": "Apas", "town": "Cebu City", "state": "Central Visayas"})
        self.assertEqual((parts["street"], parts["barangay"], parts["city"], parts["province"]), ("11 Rizal Street", "Apas", "Cebu City", ""))

    @override_settings(GEOAPIFY_API_KEY="test-key")
    def test_an_outage_gives_an_empty_list_and_short_text_is_not_sent(self):
        with patch("schools.selectors.urlopen", side_effect=OSError("down")) as call, self.assertLogs("schools.selectors", "WARNING"):
            self.assertEqual(self.client.post(URL, {"text": "Mabini"}, format="json").json(), [])
            self.assertEqual(self.client.post(URL, {"text": "Ma"}, format="json").json(), [])
        self.assertEqual(call.call_count, 1)
