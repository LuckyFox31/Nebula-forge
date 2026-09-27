"""Tests of the filter that tells whether a Cloudflare resource already has the wanted settings.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import importlib.util
import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).parent.parent / "roles/cloudflare/filter_plugins/cloudflare.py"
spec = importlib.util.spec_from_file_location("cloudflare_filters", PLUGIN)
cloudflare_filters = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cloudflare_filters)
has_settings = cloudflare_filters.FilterModule().filters()["cloudflare_has_settings"]


class HasSettingsTest(unittest.TestCase):
    def test_fields_the_api_adds_are_ignored(self):
        actual = {"id": "abc", "name": "Nebula owner", "decision": "allow", "created_at": "2026-09-27"}
        self.assertTrue(has_settings(actual, {"name": "Nebula owner", "decision": "allow"}))

    def test_a_different_value_is_a_drift(self):
        self.assertFalse(has_settings({"decision": "deny"}, {"decision": "allow"}))

    def test_a_missing_field_is_a_drift(self):
        self.assertFalse(has_settings({"name": "Nebula owner"}, {"session_duration": "24h"}))

    def test_nested_objects_may_hold_more_fields(self):
        actual = {"mfa_config": {"mfa_disabled": False, "session_duration": "24h", "amr_matching_session_duration": ""}}
        self.assertTrue(has_settings(actual, {"mfa_config": {"mfa_disabled": False, "session_duration": "24h"}}))

    def test_list_items_may_hold_more_fields(self):
        actual = {"ingress": [{"hostname": "*.example.com", "service": "http://traefik:80", "originRequest": {}}, {"service": "http_status:404"}]}
        wanted = {"ingress": [{"hostname": "*.example.com", "service": "http://traefik:80"}, {"service": "http_status:404"}]}
        self.assertTrue(has_settings(actual, wanted))

    def test_a_list_of_another_length_is_a_drift(self):
        actual = {"include": [{"email": {"email": "you@example.com"}}, {"email": {"email": "other@example.com"}}]}
        self.assertFalse(has_settings(actual, {"include": [{"email": {"email": "you@example.com"}}]}))

    def test_list_order_matters(self):
        # The order of ingress rules is their priority.
        actual = {"ingress": [{"service": "http_status:404"}, {"hostname": "*.example.com"}]}
        self.assertFalse(has_settings(actual, {"ingress": [{"hostname": "*.example.com"}, {"service": "http_status:404"}]}))

    def test_a_list_of_values_must_match_exactly(self):
        self.assertFalse(has_settings({"allowed_authenticators": ["totp"]}, {"allowed_authenticators": ["totp", "security_key"]}))

    def test_nothing_where_an_object_is_wanted_is_a_drift(self):
        self.assertFalse(has_settings({"mfa_config": None}, {"mfa_config": {"mfa_disabled": False}}))


if __name__ == "__main__":
    unittest.main()
