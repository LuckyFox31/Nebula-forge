"""The step Cloudflare of nebula install, and sudo nebula configure cloudflare (ADR 0038, #249).

The Forge creates at Cloudflare what the Previews and the Devices need: Access in front of the whole wildcard (the owner,
with a second factor, and the App Launcher where it is enrolled), the tunnel and its route to Traefik, the wildcard DNS
record towards it, and the records of code and nebula, which point to the WireGuard address of the server. Every
resource is found before it is created, and put back when it drifted: a second pass changes nothing.

It does so with the administrator token of the owner, which passes through the server without staying there. The Forge
calls the API itself, in this process, with the standard library: the token is read without echo (interact.Secret),
kept in memory for the time of the step, and sent in the header of each request alone. It never reaches a file, a
journal, the resume state, the screen the session shows again, an argument or the environment of a process: no program
runs while it is held, and every message of an error is cleared of it. Ansible was not used for this: the token would
have been an argument of its modules, copied with them, and a variable it can print (the role cloudflare, of the Mac).

Then the server keeps two limited tokens, asked with their permissions: the DNS token of Traefik (ADR 0004) and the
Access token of the Observatory (ADR 0020); a token identical to the administrator token is refused. At the end, the
owner is asked to revoke the administrator token. A later change that needs it asks it again: sudo nebula configure
cloudflare, which also puts back what drifted in Access (the Access token of the server can change it).

The settings it writes into the configuration of the server: nebula_domain, nebula_email, nebula_cloudflare_account_id,
nebula_cloudflare_tunnel_id and nebula_cloudflare_tunnel_secret (the role cloudflared builds the token of the tunnel from
them), nebula_cloudflare_dns_token (the role traefik) and nebula_cloudflare_access_token (the role observatory, and the
sync of the Guests).

What Nebula sets is described once, here. roles/cloudflare/defaults/main.yml repeats its names for the role observatory
and playbooks/verify.yml (tests/test_forge_cloudflare.py checks they agree), and the filters of the role are these.
"""

import argparse
import base64
import copy
import dataclasses
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .errors import ForgeError
from .interact import Secret

NAME = "cloudflare"
TITLE = "Cloudflare"
EXPLANATION = (
    "The Forge creates the tunnel of the Previews, their wildcard DNS record, the records of code and nebula, and "
    "Access in front of them, with an administrator token it never keeps, then asks for the two limited tokens the "
    "server keeps."
)

API = "https://api.cloudflare.com/client/v4"
TIMEOUT = 30

# What Nebula sets at Cloudflare. roles/cloudflare/defaults/main.yml repeats these names.
TUNNEL_NAME = "nebula"
TUNNEL_ORIGIN = "http://traefik:80"
WIREGUARD_HOSTS = ("code", "nebula")
WIREGUARD_ADDRESS = "10.8.0.1"
APP_NAME = "Nebula Previews"
OWNER_POLICY = "Nebula owner"
ENROLLMENT_POLICY = "Nebula owner, MFA enrollment"
GUESTS_ENROLLMENT_POLICY = "Nebula guests, MFA enrollment"
SESSION_DURATION = "24h"
# The Observatory adds one application and one policy per shared Proto: one page this large holds them all.
PAGE_SIZE = 1000
# A policy must let someone in: the Guests enrollment policy starts with an address that receives no email (RFC 2606).
GUESTS_PLACEHOLDER = "nobody@nebula.invalid"
MFA_AUTHENTICATORS = ["totp", "biometrics", "security_key"]
MFA_SESSION_DURATION = "24h"
# Fields of the Zero Trust organization the API returns but refuses to be sent back.
ORGANIZATION_COMPUTED = ("created_at", "updated_at", "has_migrated_private_apps", "is_ui_read_only")

TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,}$")
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TUNNEL_SECRET = re.compile(r"^[A-Za-z0-9+/]{43}=$")
# The answer of the step that says Cloudflare is done and the limited tokens kept: taken up again, the step then asks
# only for the revocation, never again for a token the owner may have revoked already.
CONFIGURED = "configured"
TOKENS_PAGE = "https://dash.cloudflare.com/profile/api-tokens"


@dataclasses.dataclass(frozen=True)
class Recipe:
    """A token the owner creates in the dashboard: its name, and exactly what to give it."""

    name: str
    what: str
    permissions: tuple
    resources: tuple
    template: str = ""


ADMIN_TOKEN = Recipe(
    name="Nebula administrator",
    what="the administrator token, used for this step alone: it is never written on the server",
    permissions=(
        ("Account", "Cloudflare Tunnel", "Edit"),
        ("Account", "Access: Apps and Policies", "Edit"),
        ("Account", "Access: Organizations, Identity Providers, and Groups", "Edit"),
        ("Zone", "DNS", "Edit"),
    ),
    resources=("Account Resources: Include, your account", "Zone Resources: Include, Specific zone, {domain}"),
)
DNS_TOKEN = Recipe(
    name="Nebula Traefik DNS",
    what="the DNS token, kept by the server: Traefik gets the certificate of code and nebula with it (ADR 0004)",
    template='the template "Edit zone DNS"',
    permissions=(("Zone", "DNS", "Edit"),),
    resources=("Zone Resources: Include, Specific zone, {domain}",),
)
ACCESS_TOKEN = Recipe(
    name="Nebula Observatory",
    what="the Access token, kept by the server: the Observatory invites the Guests with it (ADR 0020)",
    permissions=(
        ("Account", "Access: Apps and Policies", "Edit"),
        ("Account", "Access: Audit Logs", "Read"),
        ("Account", "Access: Organizations, Identity Providers, and Groups", "Edit"),
    ),
    resources=("Account Resources: Include, your account (no zone: it needs none)",),
)


class CloudflareError(ForgeError):
    """Cloudflare could not be reached, or refused what the Forge asked."""


class Refused(CloudflareError):
    """Cloudflare refuses the token: unknown, revoked, or without a permission."""


# What Nebula wants of Access and of the tunnel.

def wanted(domain, email):
    """Everything Nebula sets in Access, as roles/cloudflare/defaults/main.yml (cloudflare_access_wanted) describes it
    for playbooks/verify.yml."""
    wildcard = f"*.{domain}"
    mfa = {"allowed_authenticators": list(MFA_AUTHENTICATORS), "session_duration": MFA_SESSION_DURATION}

    def policy(name, who, mfa_config):
        return {"name": name, "decision": "allow", "include": [{"email": {"email": who}}], "exclude": [],
                "require": [], "session_duration": SESSION_DURATION, "mfa_config": mfa_config}

    return {
        "domain": wildcard,
        "organization": {"mfa_config": mfa},
        "owner_policy": policy(OWNER_POLICY, email, {"mfa_disabled": False, **mfa}),
        "enrollment_policy": policy(ENROLLMENT_POLICY, email, {"mfa_disabled": True}),
        "guests_enrollment_policy": policy(GUESTS_ENROLLMENT_POLICY, GUESTS_PLACEHOLDER, {"mfa_disabled": True}),
        "wildcard_app": {"name": APP_NAME, "type": "self_hosted", "domain": wildcard,
                         "session_duration": SESSION_DURATION, "auto_redirect_to_identity": True,
                         "app_launcher_visible": False},
        "app_launcher": {"name": "App Launcher", "type": "app_launcher", "session_duration": SESSION_DURATION,
                         "auto_redirect_to_identity": True},
    }


def tunnel_config(domain):
    """One route for the whole wildcard: a new Preview is only a new router of Traefik."""
    return {"ingress": [{"hostname": f"*.{domain}", "service": TUNNEL_ORIGIN}, {"service": "http_status:404"}]}


def has_settings(actual, wanted):
    """Whether a resource read from the API already has the wanted settings.

    The API returns more than it was given (id, timestamps, defaults): only the wanted fields count, at every level of
    nesting. Lists must have the same length and order (the order of ingress rules is their priority); their items are
    compared the same way.
    """
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(
            key in actual and has_settings(actual[key], value) for key, value in wanted.items()
        )
    if isinstance(wanted, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(wanted)
            and all(has_settings(a, w) for a, w in zip(actual, wanted))
        )
    return actual == wanted


def _only_emails(include):
    """Whether a list of include rules lets in some email addresses, and nothing else."""
    return bool(include) and all(isinstance(rule, dict) and list(rule) == ["email"] for rule in include)


def guests_enrollment_policy(policies, wanted_policy):
    """The policy that lets the Guests enroll their second factor in the App Launcher (ADR 0020).

    The Observatory writes its emails: they are kept, and every other setting is put back. Anything but emails, or no
    one at all, brings back the unusable address of the wanted settings.
    """
    policy = copy.deepcopy(wanted_policy)
    found = [p for p in policies if p.get("name") == wanted_policy["name"]]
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


def access_drift(state, wanted_access):
    """Lists how Access drifted from what Nebula sets, in plain words.

    Anyone holding the Access token of the server can change Access (ADR 0020): the wildcard application and its owner
    policy, the App Launcher and its two enrollment policies, the MFA of the organization and the one-time PIN must stay
    as they were set. The objects the Observatory manages (one application and one Guests policy per shared Proto) are
    not checked, nor the emails of the Guests enrollment policy, as long as it lets in emails only. playbooks/verify.yml
    reads Access with the Access token and calls this (filter cloudflare_access_drift); sudo nebula configure cloudflare
    puts back what drifted, with the administrator token.

    state: organization, identity_providers, policies, apps, as read from the API.
    wanted_access: as wanted() returns it.
    """
    drift = []
    if not has_settings(state["organization"], wanted_access["organization"]):
        drift.append(f"Zero Trust organization: its MFA settings are not {wanted_access['organization']}")

    otp = _single(state["identity_providers"], "type", "onetimepin", "one-time PIN login method", drift)

    policies = {}
    for key in ("owner_policy", "enrollment_policy", "guests_enrollment_policy"):
        name = wanted_access[key]["name"]
        policy = _single(state["policies"], "name", name, f"Access policy {name}", drift)
        if policy is None:
            continue
        policies[key] = policy
        settings = wanted_access[key]
        if key == "guests_enrollment_policy":
            if not _only_emails(policy.get("include")):
                drift.append(f"Access policy {name}: it must let in email addresses only, not {policy.get('include')}")
            settings = {k: v for k, v in settings.items() if k != "include"}
        if not has_settings(policy, settings):
            drift.append(f"Access policy {name}: its settings are not {settings}")

    def check_app(app, settings, policy_keys):
        label = f"Access application {settings['name']}"
        if not has_settings(app, settings):
            drift.append(f"{label}: its settings are not {settings}")
        wanted_policies = [
            {"id": policies[key]["id"], "precedence": index}
            for index, key in enumerate(policy_keys, start=1) if key in policies
        ]
        if len(wanted_policies) == len(policy_keys) and not has_settings(app.get("policies"), wanted_policies):
            drift.append(f"{label}: its policies are {app.get('policies')}, not {wanted_policies}")
        if otp is not None and app.get("allowed_idps") != [otp["id"]]:
            drift.append(f"{label}: its login methods are {app.get('allowed_idps')}, not the one-time PIN only")

    wildcard = wanted_access["wildcard_app"]
    app = _single(state["apps"], "name", wildcard["name"], f"Access application {wildcard['name']}", drift)
    if app is not None:
        check_app(app, wildcard, ["owner_policy"])
    for other in state["apps"]:
        hostnames = [other.get("domain")] + list(other.get("self_hosted_domains") or [])
        if other is not app and wanted_access["domain"] in hostnames:
            drift.append(f"Access application {other.get('name')}: it covers {wanted_access['domain']} too")

    launcher = wanted_access["app_launcher"]
    app = _single(state["apps"], "type", launcher["type"], "Access application App Launcher", drift)
    if app is not None:
        check_app(app, launcher, ["enrollment_policy", "guests_enrollment_policy"])
    return drift


# The API, with a token held in memory.

def api_base():
    """The API of Cloudflare; NEBULA_FORGE_CLOUDFLARE_API replaces it for the tests (a fake Cloudflare, served
    locally). sudo resets the environment: on a server, the real one is used."""
    return (os.environ.get("NEBULA_FORGE_CLOUDFLARE_API") or API).rstrip("/")


class Api:
    """The API of Cloudflare with one token, held as a Secret and revealed in the header of each request alone."""

    def __init__(self, token, base=None):
        if not isinstance(token, Secret):
            raise TypeError("the token of the API is a Secret")
        self._token = token
        self.base = base or api_base()

    @property
    def token(self):
        """The token, still a Secret: to tell it from another one."""
        return self._token

    def _clean(self, text):
        """A message without the token, whatever Cloudflare sends back."""
        return str(text).replace(self._token.reveal(), "********")

    def request(self, method, path, body=None, query=None):
        """Returns the status and the document of the answer."""
        url = self.base + path + (f"?{urllib.parse.urlencode(query)}" if query else "")
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self._token.reveal()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "nebula-forge",
        })
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                status, text = response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                status, text = error.code, error.read()
        except (urllib.error.URLError, OSError, ValueError) as error:
            reason = getattr(error, "reason", error)
            raise CloudflareError(
                f"Cloudflare could not be reached ({self._clean(reason)}): check the network of the server, then run "
                "the same command again"
            ) from None
        try:
            document = json.loads(text or b"{}")
        except ValueError:
            document = {}
        return status, document if isinstance(document, dict) else {}

    def call(self, method, path, what, body=None, query=None):
        """The document of a successful answer; Refused when Cloudflare refuses the token, CloudflareError else."""
        status, document = self.request(method, path, body, query)
        if 200 <= status < 300 and document.get("success", True):
            return document
        errors = "; ".join(
            f"{error.get('message', '')} ({error.get('code', '?')})" for error in document.get("errors") or []
            if isinstance(error, dict)
        ) or f"HTTP {status}"
        kind = Refused if status in (401, 403) else CloudflareError
        raise kind(self._clean(f"Cloudflare refuses to {what}: {errors}"))

    def result(self, method, path, what, body=None, query=None):
        return self.call(method, path, what, body, query).get("result")

    def listing(self, path, what, query=None):
        """A list the API gives in pages, refused when it does not hold in one: the Forge never guesses."""
        document = self.call("GET", path, what, query=query)
        info = document.get("result_info") or {}
        if (info.get("total_pages") or 1) > 1:
            raise CloudflareError(
                f"the list to {what} has more than one page: remove what is not Nebula's in the dashboard of Cloudflare"
            )
        result = document.get("result")
        return result if isinstance(result, list) else []


# Applying what Nebula wants.

class Changes:
    """What the Forge changed at Cloudflare, said as it goes."""

    def __init__(self, say):
        self.say = say
        self.made = []

    def note(self, text):
        self.made.append(text)
        self.say(f"  {text}")


def upsert(api, changes, label, collection, body, query=None, find_by="name"):
    """Creates a resource, or puts it back when it drifted; found by name (or another field of the body) first, so that
    running again never creates a duplicate. Returns the resource."""
    found = [item for item in api.listing(collection, f"list the {label}", query) if item.get(find_by) == body[find_by]]
    if len(found) > 1:
        raise CloudflareError(
            f"{len(found)} resources match {body[find_by]} ({label}): remove the extra ones in the dashboard of "
            "Cloudflare, then run the same command again"
        )
    if not found:
        created = api.result("POST", collection, f"create the {label}", body=body)
        changes.note(f"Created the {label}.")
        return created
    if has_settings(found[0], body):
        return found[0]
    updated = api.result("PUT", f"{collection}/{found[0]['id']}", f"put back the {label}", body=body)
    changes.note(f"Put back the {label}, which had changed.")
    return updated


@dataclasses.dataclass(frozen=True)
class Zone:
    id: str
    name: str
    account_id: str


def find_zone(api, domain):
    """The zone of the domain, in the account of the token; stops before anything is created when it is not there."""
    zones = [zone for zone in api.listing("/zones", f"read the zone {domain}", {"name": domain})
             if zone.get("name") == domain]
    if len(zones) != 1:
        raise CloudflareError(
            f"the domain {domain} is not in the Cloudflare account of this token, or the token was not given the zone "
            f"{domain}: add the domain to this account (or create the token with Zone Resources: {domain}), then run "
            "the same command again; nothing was created"
        )
    zone = zones[0]
    account = (zone.get("account") or {}).get("id")
    if not zone.get("id") or not account:
        raise CloudflareError(f"Cloudflare gives no identifier for the zone {domain} or its account")
    return Zone(zone["id"], domain, account)


def tunnel_secret_new():
    """32 random bytes in base64: the secret of the tunnel, which the role cloudflared builds its token from."""
    return base64.b64encode(os.urandom(32)).decode()


def read_tunnel(api, zone):
    """The tunnel of Nebula, if it exists; refused when it is twice, or managed locally."""
    account = f"/accounts/{zone.account_id}"
    tunnels = [tunnel for tunnel in api.listing(f"{account}/cfd_tunnel", "list the tunnels",
                                                {"is_deleted": "false", "name": TUNNEL_NAME})
               if tunnel.get("name") == TUNNEL_NAME]
    if len(tunnels) > 1 or any(tunnel.get("config_src") != "cloudflare" for tunnel in tunnels):
        raise CloudflareError(
            f"the tunnel {TUNNEL_NAME} exists twice, or is managed locally: delete it in the dashboard of Cloudflare "
            "(Networks, Connectors), then run the same command again; nothing was created"
        )
    return tunnels[0] if tunnels else None


def check_account(api, zone, tunnel, tunnel_secret):
    """What is read before anything is created: Zero Trust set up, and a tunnel that is this installation's own."""
    status, document = api.request("GET", f"/accounts/{zone.account_id}/access/organizations")
    if status in (401, 403):
        raise Refused(api._clean(
            "Cloudflare refuses to read the Zero Trust organization to this token: it lacks the permission Access: "
            "Organizations, Identity Providers, and Groups (Edit); nothing was created"
        ))
    if status != 200 or not isinstance(document.get("result"), dict):
        raise CloudflareError(
            "Zero Trust is not set up on this account: open one.dash.cloudflare.com, choose a team name and the Free "
            "plan, then run the same command again; nothing was created"
        )
    if tunnel is not None and tunnel_secret is None:
        raise CloudflareError(
            f"a tunnel named {TUNNEL_NAME} exists already in this account, created with a secret this server does not "
            "have (another installation of Nebula, which it would share): delete it in the dashboard of Cloudflare "
            "(Networks, Connectors), or install from the Recovery Kit of that installation; nothing was created"
        )
    return document["result"]


def apply_access(api, zone, wanted_access, organization, changes):
    account = f"/accounts/{zone.account_id}/access"
    # Independent MFA must be allowed for the organization before a policy can require it. The organization is written
    # back with its other settings, except what the API computes, and the inactivity rule of the service tokens when it
    # is off (read back with null values it rejects).
    if not has_settings(organization, wanted_access["organization"]):
        body = {key: value for key, value in organization.items() if key not in ORGANIZATION_COMPUTED}
        if not (organization.get("service_token_inactivity") or {}).get("enabled"):
            body.pop("service_token_inactivity", None)
        body.update(copy.deepcopy(wanted_access["organization"]))
        api.result("PUT", f"{account}/organizations", "allow the independent MFA of the Zero Trust organization",
                   body=body)
        changes.note("Allowed the independent MFA in the Zero Trust organization.")

    # The one-time PIN sends a code to the email address: no identity provider to set up.
    providers = api.listing(f"{account}/identity_providers", "list the login methods of Access")
    otp = [provider for provider in providers if provider.get("type") == "onetimepin"]
    if otp:
        otp_id = otp[0]["id"]
    else:
        otp_id = api.result("POST", f"{account}/identity_providers", "add the one-time PIN login method",
                            body={"name": "One-time PIN", "type": "onetimepin", "config": {}})["id"]
        changes.note("Added the one-time PIN login method.")

    policies_query = {"per_page": PAGE_SIZE}
    # A reusable policy of its own: the access of the owner never depends on another rule.
    owner = upsert(api, changes, f"Access policy {OWNER_POLICY}", f"{account}/policies",
                   wanted_access["owner_policy"], policies_query)
    # The second factor is enrolled in the App Launcher, which must therefore be reached without it: its own policy,
    # with the email code only. The Previews keep requiring the second factor through the policy above.
    enrollment = upsert(api, changes, f"Access policy {ENROLLMENT_POLICY}", f"{account}/policies",
                        wanted_access["enrollment_policy"], policies_query)
    # The Guests of a Proto that requires MFA enroll it there too; the Observatory writes their emails, which are kept.
    policies = api.listing(f"{account}/policies", "list the Access policies", policies_query)
    guests = upsert(api, changes, f"Access policy {GUESTS_ENROLLMENT_POLICY}", f"{account}/policies",
                    guests_enrollment_policy(policies, wanted_access["guests_enrollment_policy"]), policies_query)
    upsert(api, changes, "App Launcher", f"{account}/apps", {
        **wanted_access["app_launcher"],
        "policies": [{"id": enrollment["id"], "precedence": 1}, {"id": guests["id"], "precedence": 2}],
        "allowed_idps": [otp_id],
    }, find_by="type")
    upsert(api, changes, f"Access application {APP_NAME}", f"{account}/apps", {
        **wanted_access["wildcard_app"],
        "policies": [{"id": owner["id"], "precedence": 1}],
        "allowed_idps": [otp_id],
    })


def apply_tunnel(api, zone, tunnel, tunnel_secret, changes):
    """The tunnel, created with the secret of the configuration, routed to Traefik; returns its identifier."""
    account = f"/accounts/{zone.account_id}"
    if tunnel is None:
        tunnel = api.result("POST", f"{account}/cfd_tunnel", f"create the tunnel {TUNNEL_NAME}", body={
            "name": TUNNEL_NAME, "config_src": "cloudflare", "tunnel_secret": tunnel_secret,
        })
        changes.note(f"Created the tunnel {TUNNEL_NAME}.")
    tunnel_id = tunnel["id"]
    path = f"{account}/cfd_tunnel/{tunnel_id}/configurations"
    current = api.result("GET", path, "read the routes of the tunnel") or {}
    routes = tunnel_config(zone.name)
    if not has_settings(current.get("config"), routes):
        api.result("PUT", path, "route the wildcard to Traefik", body={"config": routes})
        changes.note(f"Routed *.{zone.name} through the tunnel to Traefik.")
    return tunnel_id


def apply_dns(api, zone, tunnel_id, changes):
    records = f"/zones/{zone.id}/dns_records"
    wildcard = f"*.{zone.name}"
    upsert(api, changes, f"DNS record {wildcard}", records, {
        "name": wildcard, "type": "CNAME", "content": f"{tunnel_id}.cfargotunnel.com", "proxied": True, "ttl": 1,
        "comment": "Previews of Nebula, through the tunnel (managed by nebula-forge)",
    }, {"name": wildcard})
    # An explicit record wins over the wildcard: code.<domain> never goes through the tunnel. Not proxied: Cloudflare
    # cannot reach this address, the Devices do, through WireGuard.
    for host in WIREGUARD_HOSTS:
        name = f"{host}.{zone.name}"
        upsert(api, changes, f"DNS record {name}", records, {
            "name": name, "type": "A", "content": WIREGUARD_ADDRESS, "proxied": False, "ttl": 1,
            "comment": "Nebula, through WireGuard only (managed by nebula-forge)",
        }, {"name": name})


def apply(api, zone, email, tunnel, tunnel_secret, say):
    """Sets everything Nebula needs at Cloudflare; Access first, so that the wildcard never resolves before it is
    protected. Returns the identifier of the tunnel and the changes made."""
    changes = Changes(say)
    organization = check_account(api, zone, tunnel, tunnel_secret)
    apply_access(api, zone, wanted(zone.name, email), organization, changes)
    tunnel_id = apply_tunnel(api, zone, tunnel, tunnel_secret, changes)
    apply_dns(api, zone, tunnel_id, changes)
    if not changes.made:
        say("  Cloudflare is as Nebula sets it: nothing changed.")
    return tunnel_id, changes.made


# What the owner sees and types.

def show_recipe(ui, recipe, domain):
    ui.say(f"Create {recipe.what}:")
    ui.say(f"  {TOKENS_PAGE}, Create Token, "
           + (f"{recipe.template}, Use template." if recipe.template else "Custom token, Get started."))
    ui.say(f"  Name: {recipe.name}.")
    ui.say("  Permissions, exactly these, one line each:")
    width = max(len(permission) for _, permission, _ in recipe.permissions)
    for scope, permission, level in recipe.permissions:
        ui.say(f"    {scope:<8}{permission:<{width}}  {level}")
    for resource in recipe.resources:
        ui.say(f"  {resource.format(domain=domain)}.")
    ui.say("  Continue to summary, Create Token, then copy the token.")


def check_domain(answer):
    domain = answer.strip().lower().rstrip(".")
    if not DOMAIN.match(domain):
        raise ValueError("This is not a domain name, such as example.com: try again.")
    return domain


def check_email(answer):
    email = answer.strip()
    if not EMAIL.match(email):
        raise ValueError("This is not an email address: try again.")
    return email


def token_check(*others):
    """The check of a token typed: its form, and never one of the others (name, Secret or value)."""

    def check(answer):
        if not TOKEN.match(answer):
            raise ValueError("This does not look like a token of Cloudflare: paste it again.")
        for name, other in others:
            value = other.reveal() if isinstance(other, Secret) else other
            if value and answer == value:
                raise ValueError(f"This is {name}: create a token of its own, with the permissions above.")
        return answer

    return check


def ask_admin_token(ui, domain, kept=()):
    """Reads the administrator token without echo until Cloudflare accepts it; returns its Api and the zone. kept: the
    limited tokens of the configuration, which the administrator token never is."""
    show_recipe(ui, ADMIN_TOKEN, domain)
    ui.say("  Revoke it at the end of this step: the Forge asks you to.")
    while True:
        token = ui.secret("Paste the administrator token", check=token_check(*kept))
        # What a terminal of the session shows again starts after it: a token typed before its question, echoed by
        # the terminal, is forgotten with the rest of the screen.
        ui.clear_screen()
        api = Api(token)
        try:
            zone = find_zone(api, domain)
        except Refused as error:
            ui.say(f"{error}.")
            ui.say("Paste it again, or create it again with the permissions above.")
            continue
        ui.say(f"The administrator token reaches {domain}, in the account {zone.account_id}.")
        return api, zone


def probe(token, checks):
    """Raises ValueError when Cloudflare refuses one of the reads a limited token must be allowed."""
    api = Api(Secret(token))
    for method, path, query, permission in checks:
        try:
            api.call(method, path, f"read with {permission}", query=query)
        except Refused:
            raise ValueError(
                f"Cloudflare refuses this token the permission {permission}: create it again with the permissions "
                "above, then paste it."
            ) from None


def dns_token_check(zone, admin, access):
    form = token_check(("the administrator token", admin), ("the Access token", access))

    def check(answer):
        form(answer)
        probe(answer, [("GET", f"/zones/{zone.id}/dns_records", {"per_page": 1}, f"Zone, DNS, of {zone.name}")])
        return answer

    return check


def access_token_check(zone, admin, dns):
    form = token_check(("the administrator token", admin), ("the DNS token", dns))
    account = f"/accounts/{zone.account_id}/access"

    def check(answer):
        form(answer)
        probe(answer, [
            ("GET", f"{account}/apps", {"per_page": 1}, "Access: Apps and Policies"),
            ("GET", f"{account}/organizations", None, "Access: Organizations, Identity Providers, and Groups"),
            ("GET", f"{account}/users", {"per_page": 1}, "Access: Audit Logs"),
        ])
        return answer

    return check


def still_accepted(api, zone):
    """Whether Cloudflare still accepts the administrator token (a token of the profile, or of the account)."""
    for path in ("/user/tokens/verify", f"/accounts/{zone.account_id}/tokens/verify"):
        try:
            status, document = api.request("GET", path)
        except CloudflareError:
            return None
        if status == 200 and (document.get("result") or {}).get("status") == "active":
            return True
    return False


def ask_revocation(ui, api=None, zone=None):
    """Asks the owner to revoke the administrator token; checks it when the Forge still holds it."""
    ui.say()
    ui.say(f"Revoke the administrator token now: {TOKENS_PAGE}, the token {ADMIN_TOKEN.name}, Delete. The server never "
           "kept it, and a change that needs it asks for a new one (sudo nebula configure cloudflare).")
    while True:
        if not ui.confirm("Is the administrator token revoked?"):
            ui.say("Revoke it as soon as you can: it can change your account of Cloudflare.")
            return False
        if api is None:
            return True
        accepted = still_accepted(api, zone)
        if accepted:
            ui.say("Cloudflare still accepts it: delete it on that page, then answer again.")
            continue
        ui.say("Cloudflare no longer accepts it." if accepted is False else "Cloudflare could not tell: check the page.")
        return True


# The step of nebula install.

def run(ctx):
    domain = ctx.ask_setting("nebula_domain", "The domain of Nebula, a zone of your Cloudflare account (example.com)",
                             check=check_domain)
    email = ctx.ask_setting("nebula_email", "Your email address: Access lets it in, with a second factor",
                            check=check_email)
    if ctx.remembered(CONFIGURED):
        ctx.ui.say("Cloudflare is set, and the limited tokens are kept.")
        ask_revocation(ctx.ui)
        return
    ctx.ui.say("Zero Trust must be set up on the account of the domain: open one.dash.cloudflare.com, choose a team "
               "name and the Free plan (if you land on its overview, it is set up already).")
    ctx.ui.say()
    settings = ctx.settings
    kept = [(f"the {name} token kept by the server", settings.get(f"nebula_cloudflare_{name}_token"))
            for name in ("dns", "access")]
    api, zone = ask_admin_token(ctx.ui, domain, kept)
    tunnel = read_tunnel(api, zone)
    secret = settings.get("nebula_cloudflare_tunnel_secret")
    ctx.ui.say("Setting Cloudflare:")
    if tunnel is None:
        # Kept before the tunnel is created with it: a Forge cut right after finds the tunnel, and its secret here. A
        # tunnel found without a secret in the configuration is another installation's: apply refuses it.
        secret = secret or tunnel_secret_new()
        ctx.save_settings(nebula_cloudflare_tunnel_secret=secret)
    tunnel_id, _ = apply(api, zone, email, tunnel, secret, ctx.ui.say)
    ctx.save_settings(nebula_cloudflare_account_id=zone.account_id, nebula_cloudflare_tunnel_id=tunnel_id)

    ctx.ui.say()
    ctx.ui.say("The server keeps two limited tokens.")
    if not ctx.setting("nebula_cloudflare_dns_token"):
        show_recipe(ctx.ui, DNS_TOKEN, domain)
    dns = ctx.secret_setting("nebula_cloudflare_dns_token", "Paste the DNS token",
                             check=dns_token_check(zone, api.token, ctx.setting("nebula_cloudflare_access_token")))
    if not ctx.setting("nebula_cloudflare_access_token"):
        ctx.ui.say()
        show_recipe(ctx.ui, ACCESS_TOKEN, domain)
        ctx.ui.say("  Cloudflare gives these permissions on the whole account: an account of Cloudflare dedicated to "
                   "Nebula is recommended.")
    ctx.secret_setting("nebula_cloudflare_access_token", "Paste the Access token",
                       check=access_token_check(zone, api.token, dns))
    ctx.remember(CONFIGURED, True)
    ask_revocation(ctx.ui, api, zone)


# The domain cloudflare of sudo nebula configure (configure.py).

CONFIGURE = "cloudflare"
CONFIGURE_HELP = "set Cloudflare again, with a new administrator token"
# No role is applied by this domain: what it writes (the email, the account and the tunnel) reaches the roles traefik,
# cloudflared and observatory at the next sudo nebula update, which the command says when it changed something.
CONFIGURE_TAGS = ()


def configure_arguments(parser):
    parser.description = (
        "Set Cloudflare again with a new administrator token, which the server never keeps: puts back what drifted in "
        "Access, the tunnel and the DNS records, or changes the email address Access lets in."
    )
    parser.add_argument("--email", metavar="ADDRESS", type=_email_argument,
                        help="the new email address of the owner, which Access lets in")


def _email_argument(text):
    try:
        return check_email(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def apply_again():
    """A previous change cut after it wrote the configuration: Cloudflare was set already, and no role is applied by
    this domain (sudo nebula update applies the configuration to the roles)."""


def configure(ctx, arguments):
    """Sets Cloudflare again from the configuration of the server, with an administrator token asked again. configure.py
    refuses a server not installed, or whose installation is in progress, and holds the lock of the state."""
    ui = ctx.ui
    settings = ctx.settings
    missing = [name for name in ("nebula_domain", "nebula_email", "nebula_cloudflare_tunnel_secret")
               if not settings.get(name)]
    if missing:
        raise ForgeError(f"the configuration lacks {', '.join(missing)}: Cloudflare was never set on this server")
    domain = settings["nebula_domain"]
    email = arguments.email or settings["nebula_email"]
    kept = [(f"the {name} token kept by the server", settings.get(f"nebula_cloudflare_{name}_token"))
            for name in ("dns", "access")]
    api, zone = ask_admin_token(ui, domain, kept)
    ui.say("Setting Cloudflare:")
    tunnel_id, _ = apply(api, zone, email, read_tunnel(api, zone), settings["nebula_cloudflare_tunnel_secret"], ui.say)
    changed = {"nebula_email": email, "nebula_cloudflare_account_id": zone.account_id,
               "nebula_cloudflare_tunnel_id": tunnel_id}
    if any(settings.get(name) != value for name, value in changed.items()):
        ctx.save_settings(**changed)
        ui.say("The configuration of the server changed: sudo nebula update applies it to the roles.")
    ask_revocation(ui, api, zone)
