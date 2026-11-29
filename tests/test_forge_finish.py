"""Tests of the end of the installation (#250, ADR 0038): the steps finish and checkup of sudo nebula install, and the
domains backups, alerts and password of sudo nebula configure.

The Forge runs as a command (tests/forge_support.py) on a fake server whose SSH already goes through WireGuard: fake
Ansible (which creates First Light once Claude is logged in, FAKE_FIRST_LIGHT_MARKER), sudo, Claude Code (logged in
once its auth login ran), restic (FAKE_RESTIC: what the bucket holds), nebula-backup (FAKE_BACKUP_STATE) and systemctl.
The proofs that matter most: skipping the backups and the alerts stops nothing; a password reaches the configuration as
its digest alone, and no secret reaches an argument, the resume state or a file but the configuration; a server whose
bucket holds the backups of another never backs up before it is restored or declared new (ADR 0015); the whole
installation ends with the Checkup and the passwords shown once.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import ROOT, SETTINGS, ForgeTest  # noqa: E402

from nebula_forge import interact, passwords  # noqa: E402
from nebula_forge.state import State  # noqa: E402

NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
CLEAR = interact.CLEAR_SCREEN
PASSWORD = "a-password-chosen-by-the-owner"
OLD_BACKUP_PASSWORD = "the-password-of-the-backups-of-the-previous-server"
ACCESS_KEY = "access-key-of-the-bucket-0123"
SECRET_KEY = "secret-key-of-the-bucket-0123456789"
BUCKET = "s3:https://s3.gra.io.cloud.ovh.net/nebula-backups"
# Skipped at the installation: the parts this step sets, and the organization of the Protos, connected afterwards.
NOT_SET_YET = (
    "nebula_observatory_password_digest", "nebula_code_server_password_digest", "nebula_ntfy_topic",
    "nebula_backup_repository", "nebula_backup_region", "nebula_backup_password", "nebula_backup_access_key_id",
    "nebula_backup_secret_access_key", "nebula_github_org", "nebula_github_app_id", "nebula_github_app_private_key",
)
GENERATE_BOTH = "y\ny\n"
SKIP_ALERTS = "n\n"
SKIP_BACKUPS = "n\n"
SKIP_BOTH = GENERATE_BOTH + SKIP_ALERTS + SKIP_BACKUPS
NEW_BUCKET = f"y\n{BUCKET}\n\n{ACCESS_KEY}\n{SECRET_KEY}\nn\n"
PREVIOUS_BUCKET = f"y\n{BUCKET}\ngra\n{ACCESS_KEY}\n{SECRET_KEY}\ny\n{OLD_BACKUP_PASSWORD}\n"
ALERTS = "y\n\ny\n"
# The bucket holds the backups of a previous server (ADR 0015): restore none now, then keep them, or declare it new.
KEEP_WAITING = "n\nn\n"
DECLARE_NEW = "n\ny\n"
LIST_SNAPSHOTS = ["restic", "snapshots", "--tag", "nebula", "--json"]
# The final screen read, then the Recovery Kit said downloaded.
KEPT_AND_DOWNLOADED = "\ny\n"
NURSERY = "claude-rc@nursery.service"
OBSERVATORY = "nebula-observatory.service"


def verifies(digest, password):
    """Whether a scrypt digest of the Observatory is the one of this password."""
    _, n, r, p, salt, _ = digest.split("$")
    salt = base64.urlsafe_b64decode(salt + "=" * (-len(salt) % 4))
    return passwords.observatory_digest(password, salt=salt) == digest


class FinishTest(ForgeTest):
    STEPS_DONE = ("preflight", "devices", "cloudflare", "ssh-switch")
    LAST_STEP = "finish"

    def setUp(self):
        super().setUp()
        self.make_server()
        self.marker = self.root / "var/lib/nebula/first-light-created"
        self.env.update(
            NEBULA_FORGE_FOREGROUND="1",
            NEBULA_FORGE_LAST_STEP=self.LAST_STEP,
            NEBULA_FORGE_SYSTEM_ROOT=str(self.root),
            FAKE_FIRST_LIGHT_MARKER=str(self.marker),
        )
        self.write_config(**{name: None for name in NOT_SET_YET})
        with self.forge_environment():
            state = State()
            state.begin("install")
            for step in self.STEPS_DONE:
                state.done(step)

    def install(self, answers="", **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        return json.loads(self.config_path.read_text())

    def status(self):
        return json.loads(self.status_path.read_text())

    def playbooks(self):
        return [call["argv"] for call in self.calls("playbook")]

    def tags(self):
        """The tags of each run of Ansible: None for the whole base."""
        runs = []
        for argv in self.playbooks():
            runs.append(argv[argv.index("--tags") + 1] if "--tags" in argv else None)
        return runs

    def assertEndOfThisRelease(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.state()["finish"]["status"], "done")

    def assertNoSecretOutsideTheConfiguration(self, *secrets):
        """No secret in an argument of a program, the resume state, or a file of the server but the configuration."""
        written = {path: data for path, data in self.everything_written().items() if path != self.config_path}
        state = self.state_path.read_text()
        for secret in secrets:
            with self.subTest(secret=secret[:6]):
                for call in self.calls():
                    self.assertNotIn(secret, json.dumps(call["argv"]))
                self.assertNotIn(secret, state)
                for path, data in written.items():
                    self.assertNotIn(secret.encode(), data, path)


class Finish(FinishTest):
    def test_skipping_the_backups_and_the_alerts_stops_nothing(self):
        result = self.install(SKIP_BOTH)
        self.assertEndOfThisRelease(result)
        settings = self.settings()
        self.assertRegex(settings["nebula_observatory_password_digest"], r"^scrypt\$32768\$8\$1\$[A-Za-z0-9_-]+\$")
        self.assertRegex(settings["nebula_code_server_password_digest"], r"^[0-9a-f]{64}$")
        for skipped in ("nebula_ntfy_topic", "nebula_backup_repository", "nebula_backup_password"):
            self.assertNotIn(skipped, settings)
        # The whole base, Claude logged in by a link and a code, then the two roles that waited for it alone.
        self.assertEqual(self.tags(), [None, "claude,first_light"])
        logins = [call["argv"] for call in self.calls("claude") if call["argv"][:2] == ["auth", "login"]]
        self.assertEqual(logins, [["auth", "login", "--claudeai"]])
        self.assertIn("https://claude.ai/oauth/authorize", result.stdout)
        self.assertTrue(self.marker.exists())
        self.assertIn("First Light is created", result.stdout)
        # The Observatory and the Nursery asked to the service manager of dev, as dev.
        asked = [call["argv"] for call in self.calls("runuser")]
        for unit in (OBSERVATORY, NURSERY):
            self.assertIn(["-u", "dev", "--", "env", "XDG_RUNTIME_DIR=/run/user/1000", "systemctl", "--user",
                           "is-active", "--quiet", unit], asked)
        # The backups and the alerts: nothing of them ran, and the Observatory knows they are not set up.
        self.assertEqual(self.calls("restic") + self.calls("nebula-backup"), [])
        self.assertNotIn(["start", "nebula-health-ping.service"], [call["argv"] for call in self.calls("systemctl")])
        self.assertEqual(self.status()["backups"], {"configured": False})
        self.assertEqual(self.status()["alerts"], {"configured": False})
        self.assertEqual(self.state()["finish"]["answers"]["alerts"], "skipped")
        self.assertEqual(self.state()["finish"]["answers"]["backups"], "skipped")

    def test_runs_claude_as_dev_and_checks_its_login_with_claude_ai(self):
        result = self.install(SKIP_BOTH)
        sudo = [call["argv"] for call in self.calls("sudo")]
        claude = self.env["NEBULA_FORGE_CLAUDE"]
        self.assertIn(["-iu", "dev", claude, "auth", "login", "--claudeai"], sudo)
        self.assertIn(["-iu", "dev", claude, "auth", "status", "--json"], sudo)
        # The code typed to Claude erased: the screen is cleared once claude auth login returned.
        login = result.stdout.index("Paste code here if prompted")
        self.assertIn(CLEAR, result.stdout[login:])

    def test_a_chosen_password_is_kept_as_its_digest_alone(self):
        answers = f"n\n{PASSWORD}\n{PASSWORD}\nn\nshort\n{PASSWORD}\nsomething-else-entirely\n{PASSWORD}\n{PASSWORD}\n"
        result = self.install(answers + SKIP_ALERTS + SKIP_BACKUPS)
        self.assertEndOfThisRelease(result)
        settings = self.settings()
        self.assertTrue(verifies(settings["nebula_observatory_password_digest"], PASSWORD))
        self.assertEqual(settings["nebula_code_server_password_digest"], passwords.code_server_digest(PASSWORD))
        self.assertIn("A password of 12 characters or more is needed.", result.stdout)
        self.assertIn("The two passwords differ: type it again.", result.stdout)
        self.assertNotIn(PASSWORD, self.config_path.read_text())
        self.assertNoSecretOutsideTheConfiguration(PASSWORD)
        # Chosen, nothing waits to be shown at the end.
        self.assertNotIn("observatory_password_unshown", self.state()["finish"].get("answers", {}))

    def test_a_generated_password_waits_for_the_final_screen_in_memory_alone(self):
        self.install(SKIP_BOTH)
        answers = self.state()["finish"]["answers"]
        self.assertIs(answers["observatory_password_unshown"], True)
        self.assertIs(answers["code-server_password_unshown"], True)

    def test_the_alerts_are_shown_once_then_kept_and_tried(self):
        result = self.install(GENERATE_BOTH + ALERTS + SKIP_BACKUPS)
        self.assertEndOfThisRelease(result)
        topic = self.settings()["nebula_ntfy_topic"]
        self.assertRegex(topic, r"^[A-Za-z0-9_-]{32,64}$")
        # Shown, then the screen erased before anything else is asked.
        self.assertLess(result.stdout.index(topic), result.stdout.index(CLEAR))
        self.assertNotIn(topic, result.stdout[result.stdout.index(CLEAR):])
        self.assertIn(["start", "nebula-health-ping.service"], [call["argv"] for call in self.calls("systemctl")])
        self.assertEqual(self.status()["alerts"], {"configured": True})
        self.assertNoSecretOutsideTheConfiguration(topic)

    def test_a_topic_not_subscribed_is_never_kept(self):
        result = self.install(GENERATE_BOTH + "y\n\nn\n" + SKIP_BACKUPS)
        self.assertEndOfThisRelease(result)
        self.assertNotIn("nebula_ntfy_topic", self.settings())
        self.assertEqual(self.state()["finish"]["answers"]["alerts"], "skipped")

    def test_a_new_bucket_gets_a_generated_password_after_restic_read_it(self):
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + NEW_BUCKET)
        self.assertEndOfThisRelease(result)
        settings = self.settings()
        self.assertEqual(settings["nebula_backup_repository"], BUCKET)
        self.assertNotIn("nebula_backup_region", settings)
        self.assertEqual((settings["nebula_backup_access_key_id"], settings["nebula_backup_secret_access_key"]),
                         (ACCESS_KEY, SECRET_KEY))
        self.assertGreaterEqual(len(settings["nebula_backup_password"]), 32)
        # restic reads the bucket with the secrets on its environment alone.
        [restic] = self.calls("restic")
        self.assertEqual(restic["argv"], ["--no-cache", "cat", "config"])
        self.assertEqual(restic["variables"], ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "RESTIC_PASSWORD",
                                               "RESTIC_REPOSITORY"])
        self.assertEqual(self.status()["backups"], {"configured": True})
        self.assertIs(self.state()["finish"]["answers"]["backups_password_unshown"], True)
        # A new bucket: nothing to decide, the server backs up from tonight on.
        self.assertEqual([call["argv"] for call in self.calls("nebula-backup")], [["state"]])
        self.assertNoSecretOutsideTheConfiguration(SECRET_KEY, ACCESS_KEY, settings["nebula_backup_password"])

    def test_a_rebuilt_server_never_backs_up_before_it_is_restored_or_declared_new(self):
        """ADR 0015: kept for a restoration, nebula-backup is never told to start fresh."""
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + PREVIOUS_BUCKET + KEEP_WAITING, FAKE_RESTIC="exists",
                              FAKE_BACKUP_STATE="awaiting-restore")
        self.assertEndOfThisRelease(result)
        settings = self.settings()
        self.assertEqual(settings["nebula_backup_password"], OLD_BACKUP_PASSWORD)
        self.assertEqual(settings["nebula_backup_region"], "gra")
        self.assertIn("This server backs up nothing until it is restored from them, or declared new", result.stdout)
        self.assertEqual([call["argv"] for call in self.calls("nebula-backup")], [["state"], LIST_SNAPSHOTS])
        self.assertEqual(self.state()["finish"]["answers"]["backups_previous_server"], "waiting")
        self.assertNotIn("backups_password_unshown", self.state()["finish"]["answers"])
        self.assertNoSecretOutsideTheConfiguration(OLD_BACKUP_PASSWORD, SECRET_KEY)

    def test_a_rebuilt_server_declared_new_starts_fresh_once_agreed(self):
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + PREVIOUS_BUCKET + DECLARE_NEW, FAKE_RESTIC="exists",
                              FAKE_BACKUP_STATE="awaiting-restore")
        self.assertEndOfThisRelease(result)
        self.assertEqual([call["argv"] for call in self.calls("nebula-backup")],
                         [["state"], LIST_SNAPSHOTS, ["start-fresh"]])
        self.assertEqual(self.state()["finish"]["answers"]["backups_previous_server"], "fresh")

    def test_a_bucket_restic_cannot_read_is_refused_then_skipped(self):
        for answer, said in (("error", "restic cannot read the bucket: Fatal: unable to open repository: Access Denied"),
                             ("exists", "the bucket holds backups already"),
                             ("wrong", "the bucket holds backups that this password does not open")):
            with self.subTest(answer):
                self.setUp()
                result = self.install(GENERATE_BOTH + SKIP_ALERTS + NEW_BUCKET + "n\n", FAKE_RESTIC=answer)
                self.assertEndOfThisRelease(result)
                self.assertIn(f"The bucket cannot be used: {said}.", result.stdout)
                self.assertNotIn("nebula_backup_repository", self.settings())
                self.assertEqual(self.state()["finish"]["answers"]["backups"], "skipped")

    def test_a_storage_that_answers_nothing_is_given_up(self):
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + NEW_BUCKET + "n\n", FAKE_RESTIC="silent",
                              NEBULA_FORGE_BUCKET_READ_TIMEOUT="1")
        self.assertEndOfThisRelease(result)
        self.assertIn("Reading the bucket...", result.stdout)
        self.assertIn("The bucket cannot be used: the storage did not answer in 1 seconds: check its endpoint and its "
                      "region.", result.stdout)
        self.assertEqual(self.state()["finish"]["answers"]["backups"], "skipped")

    def test_a_previous_bucket_without_backups_is_asked_again(self):
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + PREVIOUS_BUCKET + "y\n" + NEW_BUCKET[2:])
        self.assertEndOfThisRelease(result)
        self.assertIn("The bucket cannot be used: the bucket holds no backups of Nebula.", result.stdout)
        self.assertNotEqual(self.settings()["nebula_backup_password"], OLD_BACKUP_PASSWORD)
        self.assertEqual(len(self.calls("restic")), 2)

    def test_claude_is_asked_again_when_its_login_fails(self):
        result = self.install(SKIP_BOTH + "y\n", FAKE_CLAUDE_LOGIN_FAILS="1")
        self.assertEndOfThisRelease(result)
        self.assertIn("Claude is not logged in with claude.ai", result.stdout)
        self.assertEqual(len([call for call in self.calls("claude") if call["argv"][:2] == ["auth", "login"]]), 2)

    def test_without_claude_nothing_is_marked_done(self):
        result = self.install(SKIP_BOTH + "y\ny\n", FAKE_CLAUDE_LOGIN_FAILS="9")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("Claude is not logged in: run sudo nebula install again", result.stderr)
        self.assertEqual(self.state()["finish"]["status"], "failed")
        self.assertFalse(self.marker.exists())

    def test_taken_up_again_it_asks_nothing_already_answered(self):
        first = self.install(GENERATE_BOTH + ALERTS + NEW_BUCKET, FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(first.returncode, 1, first.output)
        self.assertEqual(self.state()["finish"]["status"], "failed")
        settings = self.settings()
        # Nothing to answer: the passwords, the alerts and the backups are in the configuration.
        second = self.install("")
        self.assertEndOfThisRelease(second)
        self.assertEqual({name: self.settings()[name] for name in settings}, settings)
        self.assertNotIn("Generate the password", second.stdout)
        # Claude logged in already, a cut after the login applies what waited for it once more, without logging in
        # again: the whole base was applied by this installation.
        third_state = self.state()
        third_state["finish"]["status"] = "running"
        self.state_path.write_text(json.dumps({"forge_state": 1, "steps": third_state}))
        runs = len(self.playbooks())
        third = self.install("")
        self.assertEndOfThisRelease(third)
        self.assertEqual(self.tags()[runs:], ["claude,first_light"])
        self.assertEqual(len([call for call in self.calls("claude") if call["argv"][:2] == ["auth", "login"]]), 1)

    def test_claude_logged_in_before_the_installation_applied_anything_the_whole_base_is_applied(self):
        (self.fake_dir / "claude-logged-in").touch()
        result = self.install(SKIP_BOTH)
        self.assertEndOfThisRelease(result)
        self.assertEqual(self.tags(), [None])
        self.assertEqual([call for call in self.calls("claude") if call["argv"][:2] == ["auth", "login"]], [])

    def test_a_nursery_that_does_not_run_stops_the_installation(self):
        refused = [["--user", "is-active", "--quiet", NURSERY]]
        result = self.install(SKIP_BOTH, FAKE_SYSTEMCTL_REFUSE=json.dumps(refused))
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("the Nursery does not run", result.stderr)
        self.assertEqual(self.state()["finish"]["status"], "failed")

    def test_first_light_not_created_stops_the_installation(self):
        result = self.install(SKIP_BOTH, FAKE_FIRST_LIGHT_MARKER="")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("First Light was not created", result.stderr)


class WholeEnd(FinishTest):
    """finish, checkup, then the final screen with the Recovery Kit (#253, tests/test_forge_recovery.py): the Checkup,
    then the passwords shown once."""

    LAST_STEP = ""

    def setUp(self):
        super().setUp()
        # The home of ops, where the Recovery Kit waits to be downloaded.
        (self.fake_dir / "home/ops").mkdir(parents=True)
        settings = self.settings()
        self.make_checked_server()
        # The configuration of the server at the end of the switch, which the healthy server of the Checkup rewrote.
        self.config_path.write_text(json.dumps(settings))
        self.config_path.chmod(0o600)
        for unit in (OBSERVATORY, NURSERY):
            self.answer(f"systemctl --user is-active --quiet {unit}", "")
        self.answer("systemctl start nebula-health-ping.service", "")

    def test_ends_with_the_checkup_and_shows_each_generated_password_once(self):
        result = self.install(SKIP_BOTH + KEPT_AND_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(self.state()["install"]["status"], "done")
        self.assertEqual(self.state()["checkup"]["status"], "done")
        self.assertEqual(self.state()["final"]["status"], "done")
        self.assertIn("Nebula is installed.", result.stdout)
        self.assertIn("https://nebula.example.test", result.stdout)
        self.assertIn("https://first-light.example.test", result.stdout)
        shown = re.findall(r"Password of (the Observatory|code-server) +(\S+)", result.stdout)
        self.assertEqual([what for what, _ in shown], ["the Observatory", "code-server"])
        settings = self.settings()
        observatory, code_server = (password for _, password in shown)
        self.assertTrue(verifies(settings["nebula_observatory_password_digest"], observatory))
        self.assertEqual(settings["nebula_code_server_password_digest"], passwords.code_server_digest(code_server))
        # Shown once, then erased; the server kept none of them, and nothing waits to be shown any more.
        last_clear = result.stdout.rindex(CLEAR)
        self.assertLess(result.stdout.index(observatory), last_clear)
        self.assertNotIn(observatory, result.stdout[last_clear:])
        self.assertNoSecretOutsideTheConfiguration(observatory, code_server)
        self.assertNotIn(observatory, self.config_path.read_text())
        self.assertFalse(any(name.endswith("_unshown") for name in self.state()["finish"].get("answers", {})))
        # No password generated again: the memory of the Forge held them from the step finish to the final screen.
        self.assertEqual(self.tags(), [None, "claude,first_light"])

    def test_a_password_lost_with_a_forge_stopped_before_it_was_shown_is_made_again(self):
        first = self.install(SKIP_BOTH, NEBULA_FORGE_LAST_STEP="finish")
        self.assertEndOfThisRelease(first)
        digest = self.settings()["nebula_observatory_password_digest"]
        second = self.install(KEPT_AND_DOWNLOADED)
        self.assertEqual(second.returncode, 0, second.output)
        self.assertIn("The password generated for the Observatory was lost when the installation stopped", second.stdout)
        [(password,)] = [match.groups() for match in re.finditer(r"Password of the Observatory +(\S+)", second.stdout)]
        self.assertNotEqual(self.settings()["nebula_observatory_password_digest"], digest)
        self.assertTrue(verifies(self.settings()["nebula_observatory_password_digest"], password))
        # Applied, each by its role.
        self.assertEqual(self.tags()[2:], ["observatory", "code_server"])

    def test_the_password_of_the_backups_generated_is_shown_at_the_end(self):
        result = self.install(GENERATE_BOTH + SKIP_ALERTS + NEW_BUCKET + KEPT_AND_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        password = self.settings()["nebula_backup_password"]
        self.assertIn(f"Password of the backups", result.stdout)
        self.assertLess(result.stdout.index(password), result.stdout.rindex(CLEAR))

    def test_a_check_that_fails_keeps_the_installation_unfinished(self):
        self.answer("sshd -T", "passwordauthentication yes\n")
        result = self.install(SKIP_BOTH)
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("a check of the Checkup above fails", result.stderr)
        self.assertEqual(self.state()["install"]["status"], "running")
        self.assertEqual(self.state()["checkup"]["status"], "failed")
        # Nothing shown yet: the passwords wait for the Checkup to pass.
        self.assertNotIn("Password of the Observatory", result.stdout)


class Configure(ForgeTest):
    """sudo nebula configure backups, alerts and password, on an installed server."""

    def setUp(self):
        super().setUp()
        self.write_config(**{name: None for name in NOT_SET_YET if name.startswith(("nebula_backup", "nebula_ntfy"))})
        self.docker = self.fake("docker", DOCKER)
        self.env.update(FAKE_CODE_SERVERS="nebula-code-shop nebula-code-blog", NEBULA_FORGE_RELEASE_DIR=str(ROOT))

    def configure(self, *arguments, input="", **env):
        result = self.forge("configure", *arguments, input=input, **env)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        return json.loads(self.config_path.read_text())

    def tags(self):
        return [call["argv"][call["argv"].index("--tags") + 1] for call in self.calls("playbook")]

    def test_adds_the_backups_shows_their_password_once_and_applies_them(self):
        result = self.configure("backups", input=NEW_BUCKET[2:] + "\n")
        self.assertEqual(result.returncode, 0, result.output)
        password = self.settings()["nebula_backup_password"]
        self.assertLess(result.stdout.index(password), result.stdout.index(CLEAR))
        self.assertNotIn(password, result.stdout[result.stdout.index(CLEAR):])
        self.assertEqual(self.tags(), ["backup"])
        self.assertEqual(json.loads(self.status_path.read_text())["backups"], {"configured": True})
        self.assertEqual(self.state()["configure-backups"]["status"], "done")

    def test_the_backups_of_a_previous_server_wait_for_their_restoration(self):
        result = self.configure("backups", input=PREVIOUS_BUCKET[2:] + KEEP_WAITING, FAKE_RESTIC="exists",
                                FAKE_BACKUP_STATE="awaiting-restore")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertIn("backs up nothing until it is restored", result.stdout)
        self.assertNotIn(["start-fresh"], [call["argv"] for call in self.calls("nebula-backup")])
        # Asked again, it may be declared new, the settings kept.
        again = self.configure("backups", input=DECLARE_NEW + "n\n", FAKE_BACKUP_STATE="awaiting-restore")
        self.assertEqual(again.returncode, 0, again.output)
        self.assertIn(["start-fresh"], [call["argv"] for call in self.calls("nebula-backup")])
        self.assertEqual(self.settings()["nebula_backup_password"], OLD_BACKUP_PASSWORD)

    def test_adds_the_alerts(self):
        result = self.configure("alerts", input="\ny\n")
        self.assertEqual(result.returncode, 0, result.output)
        topic = self.settings()["nebula_ntfy_topic"]
        self.assertLess(result.stdout.index(topic), result.stdout.index(CLEAR))
        self.assertEqual(self.tags(), ["monitoring"])
        self.assertIn(["start", "nebula-health-ping.service"], [call["argv"] for call in self.calls("systemctl")])
        self.assertEqual(json.loads(self.status_path.read_text())["alerts"], {"configured": True})

    def test_alerts_set_up_keep_their_topic_unless_told(self):
        self.write_config(**{name: None for name in NOT_SET_YET if name.startswith("nebula_backup")})
        result = self.configure("alerts", input="n\n")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(self.settings()["nebula_ntfy_topic"], SETTINGS["nebula_ntfy_topic"])
        self.assertEqual(self.calls("playbook"), [])

    def test_changes_the_password_of_the_observatory(self):
        result = self.configure("password", "observatory", input=f"n\n{PASSWORD}\n{PASSWORD}\n")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertTrue(verifies(self.settings()["nebula_observatory_password_digest"], PASSWORD))
        self.assertEqual(self.tags(), ["observatory"])
        self.assertIn("every Device logs in to the Observatory again", result.stdout)
        self.assertEqual(self.calls("docker"), [])
        self.assertNoSecret(PASSWORD)

    def test_changes_the_password_of_code_server_and_stops_those_that_run(self):
        result = self.configure("password", "code-server", input="y\n\n")
        self.assertEqual(result.returncode, 0, result.output)
        [password] = re.findall(r"^    (\S+)$", result.stdout[:result.stdout.index(CLEAR)], re.MULTILINE)
        self.assertEqual(self.settings()["nebula_code_server_password_digest"], passwords.code_server_digest(password))
        self.assertEqual(self.tags(), ["code_server"])
        stopped = [call["argv"] for call in self.calls("docker") if call["argv"][0] in ("stop", "rm")]
        self.assertEqual(stopped, [["stop", "--time", "10", "nebula-code-shop"], ["rm", "--force", "nebula-code-shop"],
                                   ["stop", "--time", "10", "nebula-code-blog"], ["rm", "--force", "nebula-code-blog"]])
        self.assertIn("open them again from the Observatory", result.stdout)
        self.assertNoSecret(password)

    def test_a_generated_password_is_shown_before_it_is_kept(self):
        """A Forge stopped once the password is on the screen leaves the old one in force, never an unknown one."""
        digest = self.settings()["nebula_observatory_password_digest"]
        result = self.configure("password", "observatory", input="y\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.settings()["nebula_observatory_password_digest"], digest)

    def test_refused_while_the_installation_runs(self):
        with self.forge_environment():
            State().begin("install")
        result = self.configure("backups")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("its installation is in progress", result.stderr)

    def assertNoSecret(self, secret):
        for call in self.calls():
            self.assertNotIn(secret, json.dumps(call["argv"]))
        for path, data in self.everything_written().items():
            self.assertNotIn(secret.encode(), data, path)


# docker container ls of the code-servers that run (FAKE_CODE_SERVERS), docker stop and rm.
DOCKER = """
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as file:
    file.write(json.dumps({"program": "docker", "argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
if sys.argv[1:3] == ["container", "ls"]:
    print("\\n".join(os.environ.get("FAKE_CODE_SERVERS", "").split()))
"""


if __name__ == "__main__":
    unittest.main()
