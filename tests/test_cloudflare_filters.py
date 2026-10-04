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
filters = cloudflare_filters.FilterModule().filters()
has_settings = filters["cloudflare_has_settings"]
access_drift = filters["cloudflare_access_drift"]
guests_enrollment_policy = filters["cloudflare_guests_enrollment_policy"]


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


OWNER = {"email": {"email": "you@example.com"}}
GUEST = {"email": {"email": "guest@example.org"}}
PLACEHOLDER = {"email": {"email": "nobody@nebula.invalid"}}

WANTED = {
    "domain": "*.example.com",
    "organization": {"mfa_config": {"allowed_authenticators": ["totp"], "session_duration": "24h"}},
    "owner_policy": {"name": "Nebula owner", "decision": "allow", "include": [OWNER], "mfa_config": {"mfa_disabled": False}},
    "enrollment_policy": {"name": "Nebula owner, MFA enrollment", "decision": "allow", "include": [OWNER], "mfa_config": {"mfa_disabled": True}},
    "guests_enrollment_policy": {"name": "Nebula guests, MFA enrollment", "decision": "allow", "include": [PLACEHOLDER], "mfa_config": {"mfa_disabled": True}},
    "wildcard_app": {"name": "Nebula Previews", "type": "self_hosted", "domain": "*.example.com"},
    "app_launcher": {"name": "App Launcher", "type": "app_launcher"},
}


def intact_state():
    """What Cloudflare returns once playbooks/cloudflare.yml has run, a Guest enrolled meanwhile."""
    return {
        "organization": {"name": "team", "mfa_config": {"allowed_authenticators": ["totp"], "session_duration": "24h"}},
        "identity_providers": [{"id": "otp", "type": "onetimepin", "name": "One-time PIN"}],
        "policies": [
            {"id": "owner", "name": "Nebula owner", "decision": "allow", "include": [OWNER], "mfa_config": {"mfa_disabled": False}},
            {"id": "enroll", "name": "Nebula owner, MFA enrollment", "decision": "allow", "include": [OWNER], "mfa_config": {"mfa_disabled": True}},
            {"id": "guests", "name": "Nebula guests, MFA enrollment", "decision": "allow", "include": [GUEST], "mfa_config": {"mfa_disabled": True}},
            # Written by the Observatory: none of the business of the drift check.
            {"id": "shop", "name": "Nebula guests of shop", "decision": "allow", "include": [GUEST]},
        ],
        "apps": [
            {"id": "wild", "name": "Nebula Previews", "type": "self_hosted", "domain": "*.example.com",
             "policies": [{"id": "owner", "precedence": 1, "name": "Nebula owner"}], "allowed_idps": ["otp"]},
            {"id": "launcher", "name": "App Launcher", "type": "app_launcher",
             "policies": [{"id": "enroll", "precedence": 1}, {"id": "guests", "precedence": 2}], "allowed_idps": ["otp"]},
            {"id": "shop-app", "name": "Nebula Proto shop", "type": "self_hosted", "domain": "shop.example.com",
             "policies": [{"id": "owner", "precedence": 1}, {"id": "shop", "precedence": 2}]},
        ],
    }


class AccessDriftTest(unittest.TestCase):
    def assertDrift(self, state, *words):
        drift = access_drift(state, WANTED)
        self.assertEqual(len(drift), 1, drift)
        for word in words:
            self.assertIn(word, drift[0])

    def test_an_intact_account_has_no_drift(self):
        self.assertEqual(access_drift(intact_state(), WANTED), [])

    def test_the_guests_written_in_the_enrollment_policy_are_no_drift(self):
        state = intact_state()
        state["policies"][2]["include"] = [PLACEHOLDER, GUEST, {"email": {"email": "other@example.net"}}]
        self.assertEqual(access_drift(state, WANTED), [])

    def test_mfa_turned_off_in_the_organization(self):
        state = intact_state()
        state["organization"]["mfa_config"] = {"allowed_authenticators": [], "session_duration": "24h"}
        self.assertDrift(state, "organization")

    def test_a_missing_one_time_pin(self):
        state = intact_state()
        state["identity_providers"] = [{"id": "gh", "type": "github"}]
        self.assertDrift(state, "one-time PIN")

    def test_another_email_let_in_by_the_owner_policy(self):
        state = intact_state()
        state["policies"][0]["include"].append(GUEST)
        self.assertDrift(state, "Nebula owner")

    def test_mfa_turned_off_on_the_owner_policy(self):
        state = intact_state()
        state["policies"][0]["mfa_config"] = {"mfa_disabled": True}
        self.assertDrift(state, "Nebula owner")

    def test_a_missing_policy(self):
        state = intact_state()
        del state["policies"][1]
        self.assertDrift(state, "Nebula owner, MFA enrollment", "missing")

    def test_a_policy_found_twice(self):
        state = intact_state()
        state["policies"].append(dict(state["policies"][0], id="owner-2"))
        self.assertDrift(state, "Nebula owner", "2")

    def test_everyone_let_in_by_the_guests_enrollment_policy(self):
        state = intact_state()
        state["policies"][2]["include"] = [GUEST, {"everyone": {}}]
        self.assertDrift(state, "Nebula guests, MFA enrollment", "email")

    def test_mfa_asked_by_the_guests_enrollment_policy(self):
        # Guests could no longer reach the App Launcher to enroll their second factor.
        state = intact_state()
        state["policies"][2]["mfa_config"] = {"mfa_disabled": False}
        self.assertDrift(state, "Nebula guests, MFA enrollment")

    def test_the_wildcard_moved_to_another_domain(self):
        state = intact_state()
        state["apps"][0]["domain"] = "*.other.example.com"
        self.assertDrift(state, "Nebula Previews")

    def test_another_policy_on_the_wildcard(self):
        state = intact_state()
        state["apps"][0]["policies"].append({"id": "shop", "precedence": 2})
        self.assertDrift(state, "Nebula Previews")

    def test_the_owner_policy_replaced_on_the_wildcard(self):
        state = intact_state()
        state["apps"][0]["policies"] = [{"id": "shop", "precedence": 1}]
        self.assertDrift(state, "Nebula Previews")

    def test_another_login_method_on_the_wildcard(self):
        state = intact_state()
        state["apps"][0]["allowed_idps"] = ["otp", "gh"]
        self.assertDrift(state, "Nebula Previews")

    def test_a_missing_wildcard_application(self):
        state = intact_state()
        del state["apps"][0]
        self.assertDrift(state, "Nebula Previews", "missing")

    def test_another_application_on_the_wildcard(self):
        state = intact_state()
        state["apps"].append({"id": "x", "name": "Open bar", "type": "self_hosted", "domain": "*.example.com", "policies": []})
        self.assertDrift(state, "Open bar", "*.example.com")

    def test_another_application_with_the_wildcard_among_its_hostnames(self):
        state = intact_state()
        state["apps"].append({"id": "x", "name": "Open bar", "type": "self_hosted", "domain": "shop.example.com",
                              "self_hosted_domains": ["shop.example.com", "*.example.com"], "policies": []})
        self.assertDrift(state, "Open bar", "*.example.com")

    def test_the_policies_of_the_app_launcher_swapped(self):
        state = intact_state()
        state["apps"][1]["policies"] = [{"id": "guests", "precedence": 1}, {"id": "enroll", "precedence": 2}]
        self.assertDrift(state, "App Launcher")

    def test_a_missing_app_launcher(self):
        state = intact_state()
        del state["apps"][1]
        self.assertDrift(state, "App Launcher", "missing")

    def test_every_drift_is_told(self):
        state = intact_state()
        state["organization"]["mfa_config"] = {}
        state["apps"][0]["domain"] = "*.other.example.com"
        self.assertEqual(len(access_drift(state, WANTED)), 2)


class GuestsEnrollmentPolicyTest(unittest.TestCase):
    WANTED = WANTED["guests_enrollment_policy"]

    def test_created_with_the_unusable_address(self):
        self.assertEqual(guests_enrollment_policy(intact_state()["policies"][:2], self.WANTED), self.WANTED)

    def test_the_emails_written_by_the_observatory_are_kept(self):
        policy = guests_enrollment_policy(intact_state()["policies"], self.WANTED)
        self.assertEqual(policy["include"], [GUEST])
        self.assertEqual(policy["mfa_config"], {"mfa_disabled": True})

    def test_the_other_settings_are_put_back(self):
        policies = intact_state()["policies"]
        policies[2]["mfa_config"] = {"mfa_disabled": False}
        self.assertEqual(guests_enrollment_policy(policies, self.WANTED)["mfa_config"], {"mfa_disabled": True})

    def test_anything_but_emails_brings_back_the_unusable_address(self):
        policies = intact_state()["policies"]
        policies[2]["include"] = [GUEST, {"everyone": {}}]
        self.assertEqual(guests_enrollment_policy(policies, self.WANTED)["include"], [PLACEHOLDER])

    def test_no_one_at_all_brings_back_the_unusable_address(self):
        policies = intact_state()["policies"]
        policies[2]["include"] = []
        self.assertEqual(guests_enrollment_policy(policies, self.WANTED)["include"], [PLACEHOLDER])

    def test_the_wanted_settings_are_not_changed(self):
        guests_enrollment_policy(intact_state()["policies"], self.WANTED)
        self.assertEqual(self.WANTED["include"], [PLACEHOLDER])


if __name__ == "__main__":
    unittest.main()
