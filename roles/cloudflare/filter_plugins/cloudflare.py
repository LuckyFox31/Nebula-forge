"""Filters of the cloudflare role."""

import copy


def cloudflare_has_settings(actual, wanted):
    """Tells whether a resource read from the Cloudflare API already has the wanted settings.

    The API returns more than it was given (id, timestamps, defaults): only the wanted fields
    count, at every level of nesting. Lists must have the same length and order (the order of
    ingress rules is their priority); their items are compared the same way.
    """
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(
            key in actual and cloudflare_has_settings(actual[key], value) for key, value in wanted.items()
        )
    if isinstance(wanted, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(wanted)
            and all(cloudflare_has_settings(a, w) for a, w in zip(actual, wanted))
        )
    return actual == wanted


def _only_emails(include):
    """Tells whether a list of include rules lets in some email addresses, and nothing else."""
    return bool(include) and all(isinstance(rule, dict) and list(rule) == ["email"] for rule in include)


def cloudflare_guests_enrollment_policy(policies, wanted):
    """The policy that lets the Guests enroll their second factor in the App Launcher (ADR 0020).

    The Observatory writes its emails: they are kept, and every other setting is put back. Anything
    but emails, or no one at all, brings back the unusable address of the wanted settings.
    """
    policy = copy.deepcopy(wanted)
    found = [p for p in policies if p.get("name") == wanted["name"]]
    if len(found) == 1 and _only_emails(found[0].get("include")):
        policy["include"] = copy.deepcopy(found[0]["include"])
    return policy


def _single(resources, field, value, label, drift):
    """The one resource whose field has this value, or None after telling the drift."""
    found = [r for r in resources if r.get(field) == value]
    if len(found) != 1:
        drift.append(f"{label}: {'missing' if not found else f'found {len(found)} times'}")
        return None
    return found[0]


def cloudflare_access_drift(state, wanted):
    """Lists how Access drifted from what playbooks/cloudflare.yml sets, in plain words.

    Anyone holding the Access token of the server can change Access (ADR 0020): the wildcard
    application and its owner policy, the App Launcher and its two enrollment policies, the MFA
    of the organization and the one-time PIN must stay as they were set. The objects the
    Observatory manages (one application and one Guests policy per shared Proto) are not checked,
    nor the emails of the Guests enrollment policy, as long as it lets in emails only.

    state: organization, identity_providers, policies, apps, as read from the API.
    wanted: domain (the wildcard), organization, owner_policy, enrollment_policy,
    guests_enrollment_policy, wildcard_app and app_launcher, as in the defaults of the role.
    """
    drift = []
    if not cloudflare_has_settings(state["organization"], wanted["organization"]):
        drift.append(f"Zero Trust organization: its MFA settings are not {wanted['organization']}")

    otp = _single(state["identity_providers"], "type", "onetimepin", "one-time PIN login method", drift)

    policies = {}
    for key in ("owner_policy", "enrollment_policy", "guests_enrollment_policy"):
        name = wanted[key]["name"]
        policy = _single(state["policies"], "name", name, f"Access policy {name}", drift)
        if policy is None:
            continue
        policies[key] = policy
        settings = wanted[key]
        if key == "guests_enrollment_policy":
            if not _only_emails(policy.get("include")):
                drift.append(f"Access policy {name}: it must let in email addresses only, not {policy.get('include')}")
            settings = {k: v for k, v in settings.items() if k != "include"}
        if not cloudflare_has_settings(policy, settings):
            drift.append(f"Access policy {name}: its settings are not {settings}")

    def check_app(app, settings, policy_keys):
        label = f"Access application {settings['name']}"
        if not cloudflare_has_settings(app, settings):
            drift.append(f"{label}: its settings are not {settings}")
        wanted_policies = [
            {"id": policies[key]["id"], "precedence": index}
            for index, key in enumerate(policy_keys, start=1) if key in policies
        ]
        if len(wanted_policies) == len(policy_keys) and not cloudflare_has_settings(app.get("policies"), wanted_policies):
            drift.append(f"{label}: its policies are {app.get('policies')}, not {wanted_policies}")
        if otp is not None and app.get("allowed_idps") != [otp["id"]]:
            drift.append(f"{label}: its login methods are {app.get('allowed_idps')}, not the one-time PIN only")

    wildcard = wanted["wildcard_app"]
    app = _single(state["apps"], "name", wildcard["name"], f"Access application {wildcard['name']}", drift)
    if app is not None:
        check_app(app, wildcard, ["owner_policy"])
    for other in state["apps"]:
        hostnames = [other.get("domain")] + list(other.get("self_hosted_domains") or [])
        if other is not app and wanted["domain"] in hostnames:
            drift.append(f"Access application {other.get('name')}: it covers {wanted['domain']} too")

    launcher = wanted["app_launcher"]
    app = _single(state["apps"], "type", launcher["type"], "Access application App Launcher", drift)
    if app is not None:
        check_app(app, launcher, ["enrollment_policy", "guests_enrollment_policy"])
    return drift


class FilterModule:
    def filters(self):
        return {
            "cloudflare_has_settings": cloudflare_has_settings,
            "cloudflare_guests_enrollment_policy": cloudflare_guests_enrollment_policy,
            "cloudflare_access_drift": cloudflare_access_drift,
        }
