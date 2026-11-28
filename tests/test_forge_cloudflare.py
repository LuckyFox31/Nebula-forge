"""Tests of the step Cloudflare of sudo nebula install, and of sudo nebula configure cloudflare (#249): the permissions
shown before each token, the domain checked before anything is created, the tunnel, the DNS and Access created then
left alone by a second pass, the limited tokens, the revocation asked at the end; and the administrator token, in no
file, no journal, no resume state, no screen shown again by the session, no argument nor environment of a process.

The Forge runs as a command (tests/forge_support.py) on a fake server, with a fake Cloudflare served on 127.0.0.1
(forge_support.FakeCloudflare); no request ever reaches Cloudflare.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import io
import json
import os
import pty
import re
import select
import signal
import subprocess
import sys
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import FORGE, ROOT, FakeCloudflare, ForgeTest  # noqa: E402

ADMIN = "admin-token-of-the-test-0123456789ABCDEFGH"
DNS = "dns-token-of-cloudflare-0123456789abcd"
ACCESS = "access-token-of-cloudflare-0123456789ab"
WEAK = "weak-token-of-the-test-0123456789abcdef"
ADMIN_PERMISSIONS = {"tunnel", "access_apps", "access_org", "dns"}
DOMAIN = "example.test"
EMAIL = "owner@example.test"
NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
ANSWERS = f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{DNS}\n{ACCESS}\ny\n"
# The step devices before it (tests/test_forge_devices.py): the public address proposed, a phone by its QR code.
DEVICES = "\nphone\n1\n\ny\nn\n"
TIMEOUT = 60


class CloudflareTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_server()
        self.env["NEBULA_FORGE_FOREGROUND"] = "1"
        # The steps before Cloudflare done first, so that each test answers the step Cloudflare alone.
        self.without_recovery_kit()
        devices = self.forge("install", input=DEVICES, NEBULA_FORGE_LAST_STEP="devices")
        self.assertEqual(self.state()["devices"]["status"], "done", devices.stdout + devices.stderr)
        self.env["NEBULA_FORGE_LAST_STEP"] = "cloudflare"
        self.cloudflare = FakeCloudflare(self, DOMAIN)
        self.cloudflare.add_token(ADMIN, ADMIN_PERMISSIONS)
        self.cloudflare.add_token(DNS, {"dns"})
        self.cloudflare.add_token(ACCESS, {"access_apps", "access_org", "access_audit"})
        self.cloudflare.add_token(WEAK, set())
        # The owner revokes the administrator token when asked to.
        self.cloudflare.revoked_at_verify = {ADMIN}
        self.env["NEBULA_FORGE_CLOUDFLARE_API"] = self.cloudflare.url

    def install(self, answers=ANSWERS, **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def configure(self, answers, *arguments):
        result = self.forge("configure", "cloudflare", *arguments, input=answers)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        return {key: value for key, value in json.loads(self.config_path.read_text()).items()
                if not key.startswith("forge_")}

    def assertStepDone(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.state()["cloudflare"]["status"], "done")

    def installed(self):
        """The installation done, as #253 will end it: nebula configure is then allowed."""
        self.assertStepDone(self.install())
        state = json.loads(self.state_path.read_text())
        state["steps"]["install"]["status"] = "done"
        self.state_path.write_text(json.dumps(state))
        self.cloudflare.requests.clear()
        self.cloudflare.revoked.clear()

    def everything(self):
        """Every file under the folder of the test, the server and the fakes: nothing escapes it."""
        return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def assertNoAdminToken(self, *outputs):
        for path, content in self.everything().items():
            self.assertNotIn(ADMIN.encode(), content, path)
        for output in outputs:
            self.assertNotIn(ADMIN, output)


class Creation(CloudflareTest):
    def test_creates_access_the_tunnel_and_the_records_then_asks_to_revoke_the_administrator_token(self):
        result = self.install()
        self.assertStepDone(result)
        fake = self.cloudflare
        # Access: the second factor allowed, the one-time PIN, the owner with it, the App Launcher where it is enrolled.
        self.assertEqual(fake.organization["mfa_config"],
                         {"allowed_authenticators": ["totp", "biometrics", "security_key"], "session_duration": "24h"})
        self.assertEqual(fake.organization["auth_domain"], "team.cloudflareaccess.com")
        [otp] = fake.items("identity_providers", type="onetimepin")
        [owner] = fake.items("policies", name="Nebula owner")
        self.assertEqual(owner["include"], [{"email": {"email": EMAIL}}])
        self.assertFalse(owner["mfa_config"]["mfa_disabled"])
        [enrollment] = fake.items("policies", name="Nebula owner, MFA enrollment")
        self.assertEqual(enrollment["include"], [{"email": {"email": EMAIL}}])
        self.assertTrue(enrollment["mfa_config"]["mfa_disabled"])
        [guests] = fake.items("policies", name="Nebula guests, MFA enrollment")
        self.assertEqual(guests["include"], [{"email": {"email": "nobody@nebula.invalid"}}])
        [launcher] = fake.items("apps", type="app_launcher")
        self.assertEqual(launcher["policies"], [{"id": enrollment["id"], "precedence": 1},
                                                {"id": guests["id"], "precedence": 2}])
        self.assertEqual(launcher["allowed_idps"], [otp["id"]])
        [previews] = fake.items("apps", name="Nebula Previews")
        self.assertEqual((previews["type"], previews["domain"]), ("self_hosted", f"*.{DOMAIN}"))
        self.assertEqual(previews["policies"], [{"id": owner["id"], "precedence": 1}])
        self.assertEqual(previews["allowed_idps"], [otp["id"]])
        # The tunnel, created with the secret the configuration keeps, routed to Traefik.
        [tunnel] = fake.items("tunnels")
        self.assertEqual((tunnel["name"], tunnel["config_src"]), ("nebula", "cloudflare"))
        settings = self.settings()
        self.assertRegex(settings["nebula_cloudflare_tunnel_secret"], r"^[A-Za-z0-9+/]{43}=$")
        self.assertEqual(fake.secrets[tunnel["id"]], settings["nebula_cloudflare_tunnel_secret"])
        self.assertEqual(fake.configurations[tunnel["id"]], {"ingress": [
            {"hostname": f"*.{DOMAIN}", "service": "http://traefik:80"}, {"service": "http_status:404"}]})
        # The wildcard through the tunnel, code and nebula to the WireGuard address alone.
        [wildcard] = fake.items("records", name=f"*.{DOMAIN}")
        self.assertEqual((wildcard["type"], wildcard["content"], wildcard["proxied"]),
                         ("CNAME", f"{tunnel['id']}.cfargotunnel.com", True))
        for host in ("code", "nebula"):
            [record] = fake.items("records", name=f"{host}.{DOMAIN}")
            self.assertEqual((record["type"], record["content"], record["proxied"]), ("A", "10.8.0.1", False))
        self.assertEqual(len(fake.items("records")), 3)
        # Access before the tunnel and the wildcard: it never resolves unprotected.
        writes = fake.writes()
        last_access = max(index for index, (_, path) in enumerate(writes) if "/access/" in path)
        self.assertLess(last_access, writes.index(("POST", f"/client/v4/accounts/{fake.ACCOUNT}/cfd_tunnel")))
        # What the roles cloudflared, traefik and observatory read, in the configuration of the server.
        self.assertEqual({name: settings[name] for name in (
            "nebula_domain", "nebula_email", "nebula_cloudflare_account_id", "nebula_cloudflare_tunnel_id",
            "nebula_cloudflare_dns_token", "nebula_cloudflare_access_token")}, {
            "nebula_domain": DOMAIN, "nebula_email": EMAIL, "nebula_cloudflare_account_id": fake.ACCOUNT,
            "nebula_cloudflare_tunnel_id": tunnel["id"], "nebula_cloudflare_dns_token": DNS,
            "nebula_cloudflare_access_token": ACCESS})
        self.assertIn("Created the tunnel nebula.", result.stdout)
        # The revocation, checked at Cloudflare.
        self.assertIn("Revoke the administrator token now", result.stdout)
        self.assertIn("Cloudflare no longer accepts it.", result.stdout)
        self.assertEqual(self.state()["cloudflare"]["answers"], {"configured": True})

    def test_shows_the_permissions_of_each_token_before_asking_for_it(self):
        output = self.install().stdout
        blocks = (
            ("Paste the administrator token (hidden)", "Name: Nebula administrator.", [
                "Account Cloudflare Tunnel", "Account Access: Apps and Policies",
                "Account Access: Organizations, Identity Providers, and Groups", "Zone    DNS",
                f"Zone Resources: Include, Specific zone, {DOMAIN}."]),
            ("Paste the DNS token (hidden)", "Name: Nebula Traefik DNS.", [
                'the template "Edit zone DNS"', "Zone    DNS", f"Zone Resources: Include, Specific zone, {DOMAIN}."]),
            ("Paste the Access token (hidden)", "Name: Nebula Observatory.", [
                "Account Access: Apps and Policies", "Account Access: Audit Logs",
                "Account Access: Organizations, Identity Providers, and Groups"]),
        )
        start = 0
        for prompt, name, lines in blocks:
            with self.subTest(prompt):
                at = output.index(prompt, start)
                recipe = output[output.rindex("\nCreate ", start, at):at]
                self.assertIn(name, recipe)
                for line in lines:
                    self.assertIn(line, " ".join(recipe.split()) if line.startswith("Account") else recipe)
                start = at
        self.assertRegex(output, r"Account +Cloudflare Tunnel +Edit")
        self.assertRegex(output, r"Account +Access: Audit Logs +Read")

    def test_a_domain_absent_from_the_account_stops_before_anything_is_created(self):
        self.cloudflare.zones = [{"id": FakeCloudflare.ZONE, "name": "other.test", "account": {"id": "a" * 32}}]
        result = self.install()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(f"the domain {DOMAIN} is not in the Cloudflare account of this token", result.stderr)
        self.assertIn("nothing was created", result.stderr)
        self.assertEqual(self.cloudflare.writes(), [])
        self.assertNotIn("nebula_cloudflare_tunnel_secret", self.settings())
        self.assertEqual(self.state()["cloudflare"]["status"], "failed")
        self.assertNoAdminToken(result.output)

    def test_an_account_without_zero_trust_stops_before_anything_is_created(self):
        self.cloudflare.organization = None
        result = self.install()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("Zero Trust is not set up on this account", result.stderr)
        self.assertEqual(self.cloudflare.writes(), [])

    def test_a_tunnel_of_another_installation_stops_before_anything_is_created(self):
        self.cloudflare.collections["tunnels"].append({"id": "11111111-2222-4333-8444-555555555555", "name": "nebula",
                                                       "config_src": "cloudflare", "created_at": "2025-01-01"})
        result = self.install()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("a tunnel named nebula exists already in this account, created with a secret this server does "
                      "not have", result.stderr)
        self.assertEqual(self.cloudflare.writes(), [])

    def test_a_second_pass_changes_nothing(self):
        first = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n")  # cut at the DNS token, after Cloudflare is set
        self.assertIn("the input ended before an answer", first.stderr)
        self.assertEqual(self.state()["cloudflare"]["status"], "failed")
        made = list(self.cloudflare.writes())
        secret = self.settings()["nebula_cloudflare_tunnel_secret"]
        second = self.install(f"{ADMIN}\n{DNS}\n{ACCESS}\ny\n")
        self.assertStepDone(second)
        self.assertEqual(self.cloudflare.writes(), made)
        self.assertIn("Cloudflare is as Nebula sets it: nothing changed.", second.stdout)
        self.assertNotIn("The domain of Nebula", second.stdout)
        self.assertEqual(self.settings()["nebula_cloudflare_tunnel_secret"], secret)
        self.assertEqual(len(self.cloudflare.items("tunnels")), 1)

    def test_a_cut_at_the_revocation_asks_for_no_token_again(self):
        first = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{DNS}\n{ACCESS}\n")
        self.assertIn("Is the administrator token revoked?", first.stdout)
        self.cloudflare.requests.clear()
        second = self.install("y\n")
        self.assertStepDone(second)
        self.assertNotIn("Paste", second.stdout)
        self.assertEqual(self.cloudflare.requests, [])

    def test_a_cut_during_the_creation_takes_the_tunnel_up_with_its_secret(self):
        """The tunnel created, then the Forge cut before the end of the step: the secret was kept before it."""
        self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n")
        state = json.loads(self.config_path.read_text())
        del state["nebula_cloudflare_tunnel_id"], state["nebula_cloudflare_account_id"]
        self.config_path.write_text(json.dumps(state))
        result = self.install(f"{ADMIN}\n{DNS}\n{ACCESS}\ny\n")
        self.assertStepDone(result)
        self.assertEqual(len(self.cloudflare.items("tunnels")), 1)
        self.assertEqual(self.settings()["nebula_cloudflare_tunnel_id"], self.cloudflare.items("tunnels")[0]["id"])


class Tokens(CloudflareTest):
    def test_a_token_cloudflare_refuses_is_asked_again(self):
        result = self.install(f"{DOMAIN}\n{EMAIL}\nunknown-token-of-the-test-0123456789\nshort\n{ADMIN}\n{DNS}\n"
                              f"{ACCESS}\ny\n")
        self.assertStepDone(result)
        self.assertIn("Cloudflare refuses to read the zone example.test: Invalid API Token (1000).", result.stdout)
        self.assertIn("This does not look like a token of Cloudflare: paste it again.", result.stdout)

    def test_a_limited_token_identical_to_the_administrator_token_is_refused(self):
        result = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{ADMIN}\n{DNS}\n{ADMIN}\n{DNS}\n{ACCESS}\ny\n")
        self.assertStepDone(result)
        self.assertEqual(result.stdout.count("This is the administrator token: create a token of its own, with the "
                                             "permissions above."), 2)
        self.assertIn("This is the DNS token: create a token of its own", result.stdout)
        self.assertEqual(self.settings()["nebula_cloudflare_dns_token"], DNS)
        self.assertEqual(self.settings()["nebula_cloudflare_access_token"], ACCESS)
        self.assertNoAdminToken(result.output)

    def test_a_limited_token_without_its_permissions_is_refused(self):
        result = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{WEAK}\n{DNS}\n{WEAK}\n{ACCESS}\ny\n")
        self.assertStepDone(result)
        self.assertIn(f"Cloudflare refuses this token the permission Zone, DNS, of {DOMAIN}", result.stdout)
        self.assertIn("Cloudflare refuses this token the permission Access: Apps and Policies", result.stdout)

    def test_an_access_token_without_its_audit_logs_is_refused(self):
        self.cloudflare.add_token(ACCESS, {"access_apps", "access_org"})
        result = self.install()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("Cloudflare refuses this token the permission Access: Audit Logs", result.stdout)
        self.assertNotIn("nebula_cloudflare_access_token", self.settings())

    def test_the_administrator_token_is_never_a_limited_token_kept(self):
        self.cloudflare.add_token(ACCESS, ADMIN_PERMISSIONS | {"access_audit"})
        self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{DNS}\n{ACCESS}\n")  # cut at the revocation
        state = json.loads(self.state_path.read_text())
        del state["steps"]["cloudflare"]["answers"]
        self.state_path.write_text(json.dumps(state))
        result = self.install(f"{ACCESS}\n{ADMIN}\ny\n")
        self.assertStepDone(result)
        self.assertIn("This is the access token kept by the server: create a token of its own", result.stdout)

    def test_the_revocation_is_checked_and_asked_again_while_cloudflare_accepts_the_token(self):
        self.cloudflare.revoked_at_verify = set()
        result = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n{DNS}\n{ACCESS}\ny\nn\n")
        self.assertStepDone(result)
        self.assertIn("Cloudflare still accepts it: delete it on that page, then answer again.", result.stdout)
        self.assertIn("Revoke it as soon as you can: it can change your account of Cloudflare.", result.stdout)


class Secrecy(CloudflareTest):
    def test_the_administrator_token_is_in_no_file_journal_state_or_output(self):
        result = self.install()
        self.assertStepDone(result)
        self.assertNoAdminToken(result.stdout, result.stderr)
        # It went to Cloudflare alone, in the header of the requests of the step.
        used = {request["token"] for request in self.cloudflare.requests}
        self.assertEqual(used, {ADMIN, DNS, ACCESS})
        for request in self.cloudflare.requests:
            self.assertNotIn(ADMIN, json.dumps([request["path"], request["query"], request["body"]]))
        for call in self.calls():
            self.assertNotIn(ADMIN, json.dumps(call))

    def test_an_error_of_cloudflare_never_repeats_the_token(self):
        """Cloudflare sends back the token it refuses: the Forge says the error without it."""
        original, fake = self.cloudflare.error, self.cloudflare

        def echoing(status, code, message):
            return original(status, code, f"{message} for Bearer {fake.requests[-1]['token']}")

        fake.error = echoing
        fake.add_token(ADMIN, set())  # no permission yet: Cloudflare refuses it the zone
        result = self.install(f"{DOMAIN}\n{EMAIL}\n{ADMIN}\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("Cloudflare refuses to read the zone example.test: Authentication error for Bearer ******** "
                      "(10000).", result.stdout)
        self.assertNoAdminToken(result.stdout, result.stderr)

    def test_no_program_runs_and_no_environment_holds_the_token_while_it_is_held(self):
        """In the Forge itself: the step starts no process, and changes no variable of its environment."""
        from nebula_forge import cloudflare, install, interact

        class Started:
            NAME, TITLE, EXPLANATION = "started", "Started", "Starts the installation."

            @staticmethod
            def run(ctx):
                ctx.start_installation()

        environment = dict(os.environ)
        ui = interact.Terminal(io.StringIO(ANSWERS), io.StringIO())
        refused = AssertionError("a program ran during the step Cloudflare")
        with self.forge_environment(), \
                unittest.mock.patch("subprocess.Popen", side_effect=refused), \
                unittest.mock.patch("os.execv", side_effect=refused), \
                unittest.mock.patch("os.system", side_effect=refused), \
                unittest.mock.patch("os.posix_spawn", side_effect=refused, create=True):
            with self.assertRaises(Exception) as raised:
                install.run(ui, {"ssh": True}, steps=[Started, cloudflare])
            self.assertIn("not part of this release", str(raised.exception))
            self.assertNotIn(ADMIN, json.dumps(dict(os.environ)))
        self.assertEqual(dict(os.environ), environment)
        self.assertNotIn(ADMIN, ui.output.getvalue())
        self.assertNoAdminToken()


class Configure(CloudflareTest):
    def test_asks_the_administrator_token_again_and_puts_back_what_drifted(self):
        self.installed()
        fake = self.cloudflare
        [owner] = fake.items("policies", name="Nebula owner")
        owner["include"] = [{"everyone": {}}]
        fake.collections["records"] = [r for r in fake.collections["records"] if r["name"] != f"code.{DOMAIN}"]
        fake.organization["mfa_config"] = {"allowed_authenticators": ["totp"], "session_duration": "720h"}
        result = self.configure(f"{ADMIN}\ny\n")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertLess(result.stdout.index("Name: Nebula administrator."),
                        result.stdout.index("Paste the administrator token (hidden)"))
        self.assertIn("Put back the Access policy Nebula owner, which had changed.", result.stdout)
        self.assertIn(f"Created the DNS record code.{DOMAIN}.", result.stdout)
        self.assertIn("Allowed the independent MFA in the Zero Trust organization.", result.stdout)
        self.assertEqual(fake.items("policies", name="Nebula owner")[0]["include"], [{"email": {"email": EMAIL}}])
        self.assertIn("Cloudflare no longer accepts it.", result.stdout)
        self.assertNoAdminToken(result.output)
        # Then nothing more to put back.
        fake.requests.clear()
        fake.revoked.clear()
        again = self.configure(f"{ADMIN}\ny\n")
        self.assertEqual(again.returncode, 0, again.output)
        self.assertEqual(fake.writes(), [])
        self.assertIn("Cloudflare is as Nebula sets it: nothing changed.", again.stdout)
        self.assertNotIn("The configuration of the server changed", again.stdout)
        self.assertEqual([call for call in self.calls("playbook") if "traefik,cloudflared,observatory" in call["argv"]],
                         [])

    def test_changes_the_email_access_lets_in(self):
        self.installed()
        changed_at = json.loads(self.config_path.read_text())["forge_changed_at"]
        result = self.configure(f"{ADMIN}\ny\n", "--email", "new@example.test")
        self.assertEqual(result.returncode, 0, result.output)
        for name in ("Nebula owner", "Nebula owner, MFA enrollment"):
            self.assertEqual(self.cloudflare.items("policies", name=name)[0]["include"],
                             [{"email": {"email": "new@example.test"}}])
        self.assertEqual(self.settings()["nebula_email"], "new@example.test")
        self.assertIn("The configuration of the server changed: applying the roles traefik, cloudflared, "
                      "observatory...", result.stdout)
        # The roles that read the email applied once the administrator token is no longer used.
        argv = self.calls("playbook")[-1]["argv"]
        self.assertEqual(argv[argv.index("--tags") + 1], "traefik,cloudflared,observatory")
        self.assertLess(result.stdout.index("Cloudflare no longer accepts it."),
                        result.stdout.index("applying the roles"))
        self.assertIsNotNone(changed_at)

    def test_refuses_during_an_installation_and_without_one(self):
        self.assertStepDone(self.install())
        self.cloudflare.requests.clear()
        for cut in (False, True):
            if cut:
                self.config_path.unlink()
                self.state_path.unlink()
            with self.subTest(installation="none" if cut else "in progress"):
                result = self.configure(f"{ADMIN}\n")
                self.assertEqual(result.returncode, 1)
                self.assertIn("Nebula is not installed on this server, or its installation is in progress",
                              result.stderr)
                self.assertEqual(self.cloudflare.requests, [])

    def test_needs_root(self):
        result = self.forge("configure", "cloudflare", NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula configure changes the base of the server: it runs as root alone", result.stderr)


class Session(CloudflareTest):
    """In the session of the installation, as the owner types in an SSH session: the token typed without echo is
    neither on his screen, nor in what the session shows again to a terminal that comes back, nor in its journal."""

    def setUp(self):
        super().setUp()
        del self.env["NEBULA_FORGE_FOREGROUND"]
        self.addCleanup(self.stop_service)

    def stop_service(self):
        path = self.root / "run/install.pid"
        if path.exists():
            try:
                os.kill(int(path.read_text()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass

    def test_the_token_typed_is_not_shown_again_nor_journaled(self):
        pid, terminal = pty.fork()
        if pid == 0:
            os.chdir(self.root)
            os.execve(sys.executable, [sys.executable, "-I", str(FORGE), "install"], self.env)
        screen = b""

        def read_until(text):
            nonlocal screen
            deadline = time.monotonic() + TIMEOUT
            while text not in screen and time.monotonic() < deadline:
                ready, _, _ = select.select([terminal], [], [], 0.5)
                if ready:
                    try:
                        screen += os.read(terminal, 65536)
                    except OSError:
                        break
            self.assertIn(text, screen, screen.decode(errors="replace"))

        for prompt, answer in ((b"The domain of Nebula", DOMAIN), (b"Your email address", EMAIL),
                               (b"Paste the administrator token (hidden): ", ADMIN)):
            read_until(prompt)
            os.write(terminal, answer.encode() + b"\r")
        read_until(b"Paste the DNS token (hidden): ")
        # Another terminal comes back to the session: what it is shown again.
        again = subprocess.run([sys.executable, "-I", str(FORGE), "install"], capture_output=True, input="",
                               cwd=self.root, env=self.env, timeout=TIMEOUT)
        self.assertIn(b"coming back to the installation in progress", again.stderr)
        self.assertIn(b"Paste the DNS token", again.stdout)
        os.close(terminal)
        os.waitpid(pid, 0)
        self.assertNotIn(ADMIN.encode(), screen)
        self.assertNotIn(ADMIN.encode(), again.stdout + again.stderr)
        self.assertNoAdminToken()
        self.assertTrue((self.fake_dir / "service.log").exists())
        self.assertTrue(self.cloudflare.items("tunnels"))


class Description(unittest.TestCase):
    def test_the_role_cloudflare_repeats_the_names_the_forge_sets(self):
        """roles/cloudflare/defaults/main.yml gives these names to the role observatory and to playbooks/verify.yml."""
        from nebula_forge import cloudflare

        defaults = (ROOT / "roles/cloudflare/defaults/main.yml").read_text()

        def value(name):
            match = re.search(rf"^{name}: (.+)$", defaults, re.MULTILINE)
            self.assertIsNotNone(match, name)
            return match[1].strip()

        for name, wanted in {
            "cloudflare_tunnel_name": cloudflare.TUNNEL_NAME, "cloudflare_tunnel_origin": cloudflare.TUNNEL_ORIGIN,
            "cloudflare_wireguard_address": cloudflare.WIREGUARD_ADDRESS,
            "cloudflare_access_app_name": cloudflare.APP_NAME, "cloudflare_access_policy_name": cloudflare.OWNER_POLICY,
            "cloudflare_access_enrollment_policy_name": cloudflare.ENROLLMENT_POLICY,
            "cloudflare_access_guests_enrollment_policy_name": cloudflare.GUESTS_ENROLLMENT_POLICY,
            "cloudflare_access_session_duration": cloudflare.SESSION_DURATION,
            "cloudflare_access_page_size": str(cloudflare.PAGE_SIZE),
            "cloudflare_access_guests_placeholder": cloudflare.GUESTS_PLACEHOLDER,
            "cloudflare_mfa_session_duration": cloudflare.MFA_SESSION_DURATION,
        }.items():
            with self.subTest(name):
                self.assertEqual(value(name), wanted)
        for host in cloudflare.WIREGUARD_HOSTS:
            self.assertIn(f"\n  - {host}\n", defaults)
        authenticators = defaults.split("cloudflare_mfa_authenticators:\n", 1)[1].split("\n\n")[0]
        self.assertEqual(re.findall(r"^  - (\S+)$", authenticators, re.MULTILINE), cloudflare.MFA_AUTHENTICATORS)

    def test_the_filters_of_the_role_are_the_functions_of_the_forge(self):
        from nebula_forge import cloudflare

        plugin = (ROOT / "roles/cloudflare/filter_plugins/cloudflare.py")
        namespace = {"__file__": str(plugin), "__name__": "cloudflare_filters"}
        exec(compile(plugin.read_text(), str(plugin), "exec"), namespace)
        filters = namespace["FilterModule"]().filters()
        self.assertIs(filters["cloudflare_access_drift"], cloudflare.access_drift)
        self.assertIs(filters["cloudflare_has_settings"], cloudflare.has_settings)

    def test_access_drift_sees_the_settings_the_forge_sets_as_intact(self):
        from nebula_forge import cloudflare

        wanted = cloudflare.wanted(DOMAIN, EMAIL)
        ids = {"owner_policy": "p1", "enrollment_policy": "p2", "guests_enrollment_policy": "p3"}
        state = {
            "organization": {"name": "team", **wanted["organization"]},
            "identity_providers": [{"id": "otp", "type": "onetimepin"}],
            "policies": [{**wanted[key], "id": ids[key]} for key in ids],
            "apps": [
                {**wanted["wildcard_app"], "id": "a1", "policies": [{"id": "p1", "precedence": 1}],
                 "allowed_idps": ["otp"]},
                {**wanted["app_launcher"], "id": "a2", "allowed_idps": ["otp"],
                 "policies": [{"id": "p2", "precedence": 1}, {"id": "p3", "precedence": 2}]},
            ],
        }
        self.assertEqual(cloudflare.access_drift(state, wanted), [])
        state["policies"][0]["include"] = [{"everyone": {}}]
        self.assertEqual(len(cloudflare.access_drift(state, wanted)), 1)


if __name__ == "__main__":
    unittest.main()
