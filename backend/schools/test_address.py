import io
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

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
        answer = io.BytesIO(b'{"results": [{"formatted": "Mabini Street, Manila, Philippines"}, {}]}')
        with patch("schools.selectors.urlopen", return_value=answer) as call:
            self.assertEqual(self.client.post(URL, {"text": "Mabini"}, format="json").json(), ["Mabini Street, Manila, Philippines"])
        self.assertIn("countrycode%3Aph", call.call_args.args[0])

    @override_settings(GEOAPIFY_API_KEY="test-key")
    def test_an_outage_gives_an_empty_list_and_short_text_is_not_sent(self):
        with patch("schools.selectors.urlopen", side_effect=OSError("down")) as call, self.assertLogs("schools.selectors", "WARNING"):
            self.assertEqual(self.client.post(URL, {"text": "Mabini"}, format="json").json(), [])
            self.assertEqual(self.client.post(URL, {"text": "Ma"}, format="json").json(), [])
        self.assertEqual(call.call_count, 1)
