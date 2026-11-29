"""Tests of sudo nebula update (ADR 0040, #254) and of sudo nebula update --from <archive> (#244): the version found on
GitHub, verified, shown with its notes and confirmed, then the roles applied on the server, in a local connection,
from its configuration, by an Ansible the Forge pins in its own environment, the migrations of the new version played
around them, and the Checkup at the end.

The Forge runs as a command (tests/forge_support.py) on the healthy server of the Checkup: a fake Python of the system
builds a fake environment, whose Python plays pip, ansible-galaxy and ansible-playbook and notes what it is given; a
fake GitHub on the loopback address publishes versions whose archives carry the Forge of this repository, and a fake gh
verifies their attestations. Real Ansible is never run here: that the roles reach changed=0 on a second run is proven
on a real server (#256). Nothing reaches GitHub.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import fcntl
import io
import json
import os
import pathlib
import re
import signal
import stat
import sys
import tarfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))

import forge_support  # noqa: E402
from forge_support import ROOT, SECRETS, ForgeTest  # noqa: E402

sys.path.insert(0, str(ROOT / "forge"))
from nebula_forge import doctor  # noqa: E402


class ForgeUpdateTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_checked_server()
        # The application in the command itself: its session is proven apart (UpdateInItsSession).
        self.env["NEBULA_FORGE_FOREGROUND"] = "1"

    def update(self, archive=None, **env):
        return self.forge("update", "--from", str(archive or self.make_archive()), **env)

    def assertApplied(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("The base of the server is applied", result.stdout)
        self.assertIn(f"Checkup: {len(doctor.CHECKS)} passed", result.stdout)

    def programs(self):
        """The programs the update ran, those the Checkup reads with aside."""
        return [program for program in super().programs() if program not in forge_support.READERS]


class UpdateTest(ForgeUpdateTest):

    def test_refuses_to_run_without_root(self):
        self.write_config()
        result = self.update(NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula: error: nebula update changes the base of the server: it runs as root alone", result.stderr)
        self.assertIn("sudo nebula update", result.stderr)
        self.assertFalse(self.forge_dir.exists())
        self.assertFalse(self.state_path.exists())
        self.assertEqual(self.calls(), [])

    def test_says_that_a_local_archive_is_not_verified(self):
        self.write_config()
        archive = self.make_archive()
        result = self.update(archive)
        self.assertApplied(result)
        self.assertIn(f"WARNING: {archive} is a local archive: nebula does not verify where it comes from.", result.stderr)

    def test_reads_the_recap_ansible_colors_in_a_terminal(self):
        self.write_config()
        code, written = self.forge_in_a_terminal("update", "--from", str(self.make_archive()), FAKE_PLAYBOOK_CHANGED="3")
        self.assertEqual(code, 0, written)
        self.assertIn("The base of the server is applied: 3 changed.", written)
        self.assertNotIn("the roles were not all applied", written)

    def test_a_failed_task_is_still_seen_under_the_colors_of_a_terminal(self):
        self.write_config()
        code, written = self.forge_in_a_terminal("update", "--from", str(self.make_archive()), FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(code, 1, written)
        self.assertIn("the roles were not all applied (exit code 2 of Ansible)", written)
        self.assertIn("\x1b[1;31mnebula: error:\x1b[0m", written)

    def test_shows_the_roles_one_by_one_in_a_terminal_never_the_output_of_ansible(self):
        self.write_config()
        lines = ["TASK [Gathering Facts] ****", "ok: [server]",
                 "TASK [base : Install the packages] ****", "\x1b[0;33mchanged: [server]\x1b[0m",
                 "TASK [base : Set the timezone] ****", "ok: [server]",
                 "TASK [docker : Install Docker] ****", "ok: [server]",
                 "RUNNING HANDLER [docker : Restart Docker] ****", "changed: [server]"]
        code, written = self.forge_in_a_terminal("update", "--from", str(self.make_archive()),
                                                 FAKE_PLAYBOOK_CHANGED="2", FAKE_PLAYBOOK_LINES=json.dumps(lines))
        self.assertEqual(code, 0, written)
        plain = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", written)
        self.assertRegex(plain, r"✓ preparation +1 task · \d+s\n")
        self.assertRegex(plain, r"✓ base +2 tasks · 1 changed · \d+s\n")
        self.assertRegex(plain, r"✓ docker +1 task · \d+s\n")
        self.assertRegex(plain, r"✓ restarts +1 task · 1 changed · \d+s\n")
        self.assertRegex(plain, r"5 tasks in \d+s\n")
        self.assertIn("base › Install the packages", plain)
        for hidden in ("TASK [", "PLAY RECAP", "ok: [server]", "ok=42"):
            self.assertNotIn(hidden, plain)
        self.assertIn("The base of the server is applied: 2 changed.", plain)

    def test_a_task_that_fails_is_shown_whole_in_a_terminal_its_secrets_masked(self):
        self.write_config()
        secret = SECRETS["nebula_cloudflare_dns_token"]
        lines = ["TASK [base : Install the packages] ****", "ok: [server]",
                 "TASK [backup : Read the bucket] ****", "fatal: [server]: FAILED! => ", "    msg: |-",
                 f"        no such bucket with {secret}",
                 "TASK [monitoring : Probe] ****", "fatal: [server]: FAILED! => ", "    msg: refused", "...ignoring"]
        code, written = self.forge_in_a_terminal("update", "--from", str(self.make_archive()),
                                                 FAKE_PLAYBOOK_FAILS="1", FAKE_PLAYBOOK_LINES=json.dumps(lines))
        self.assertEqual(code, 1, written)
        plain = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", written)
        self.assertIn("TASK [backup : Read the bucket] ****\nfatal: [server]: FAILED! => \n    msg: |-\n"
                      "        no such bucket with ********\n", plain)
        self.assertNotIn(secret, written)
        self.assertRegex(plain, r"✗ backup +1 task · \d+s\n")
        # A failure the role ignores is none: its task is not shown.
        self.assertNotIn("msg: refused", plain)
        self.assertRegex(plain, r"✓ monitoring +1 task · \d+s\n")

    def test_applies_the_roles_of_the_release_in_a_local_connection(self):
        self.write_config()
        result = self.update(FAKE_PLAYBOOK_CHANGED="3")
        self.assertApplied(result)
        release = self.release()
        self.assertEqual((release / "VERSION").read_text(), "1.0.0-test\n")
        self.assertIn("Applying nebula-1.0.0-test on this server.", result.stdout)
        [playbook] = self.calls("playbook")
        self.assertEqual(
            playbook["argv"],
            ["-m", "ansible", "playbook", "-i", str(release / "forge/inventory.yml"), str(release / "playbooks/site.yml"),
             "--extra-vars", json.dumps({"forge_config_file": str(self.config_path)}), "--force-handlers"],
        )
        self.assertEqual(playbook["cwd"], str(release))
        self.assertEqual(playbook["env"]["ANSIBLE_CONFIG"], str(release / "forge/ansible.cfg"))
        self.assertEqual(playbook["env"]["ANSIBLE_COLLECTIONS_PATH"], str(self.forge_dir / "venv/collections"))
        self.assertIn("server                     : ok=42   changed=3", result.stdout)
        self.assertIn("The base of the server is applied: 3 changed.", result.stdout)
        self.assertEqual({step: entry["status"] for step, entry in self.state().items()},
                         {"release": "done", "update": "done", "ansible": "done", "apply": "done"})
        self.assertEqual(self.state()["apply"]["changed"], 3)

    def test_installs_ansible_pinned_by_hash_in_its_own_environment(self):
        self.write_config()
        self.assertApplied(self.update())
        release, venv = self.release(), self.forge_dir / "venv"
        self.assertEqual(self.programs(), ["python3", "python3", "pip", "galaxy", "playbook"])
        probe, create = self.calls("python3")
        self.assertEqual(probe["argv"], ["-c", "import ensurepip, venv"])
        self.assertEqual(create["argv"], ["-m", "venv", str(self.forge_dir / "venv.new")])
        [pip] = self.calls("pip")
        self.assertEqual(
            pip["argv"],
            ["-m", "pip", "install", "--require-hashes", "--only-binary=:all:", "--no-input",
             "--disable-pip-version-check", "--no-cache-dir", "-r", str(release / "forge/requirements-ansible.txt")],
        )
        [galaxy] = self.calls("galaxy")
        self.assertEqual(
            galaxy["argv"],
            ["-m", "ansible", "galaxy", "collection", "install", "-r", str(release / "requirements.yml"),
             "-p", str(self.forge_dir / "venv.new/collections")],
        )
        self.assertTrue((venv / "collections/ansible_collections").is_dir())
        self.assertFalse((self.forge_dir / "venv.new").exists())

    def test_the_pinned_ansible_hashes_every_package(self):
        requirements = (forge_support.ROOT / "forge/requirements-ansible.txt").read_text()
        packages = [line for line in requirements.splitlines() if line and not line.startswith((" ", "#"))]
        self.assertIn("ansible-core==2.21.4 \\", packages)
        for line in packages:
            self.assertRegex(line, r"^[a-z0-9-]+==[0-9.]+ \\$")
        self.assertEqual(requirements.count("==") , len(packages))

    def test_a_second_run_keeps_the_environment_and_the_release(self):
        self.write_config()
        archive = self.make_archive()
        self.assertApplied(self.update(archive))
        self.log.unlink()
        self.assertApplied(self.update(archive))
        self.assertEqual(self.programs(), ["playbook"])
        self.assertEqual(sorted(path.name for path in self.forge_dir.iterdir()), ["release", "venv"])

    def test_new_pins_build_the_environment_again_and_the_old_release_goes(self):
        self.write_config()
        self.assertApplied(self.update())
        self.log.unlink()
        pins = (forge_support.ROOT / "forge/requirements-ansible.txt").read_text() + "# bumped\n"
        self.assertApplied(self.update(self.make_archive("1.0.1-test", files={"forge/requirements-ansible.txt": pins})))
        self.assertEqual(self.programs(), ["python3", "python3", "pip", "galaxy", "playbook"])
        self.assertEqual((self.release() / "VERSION").read_text(), "1.0.1-test\n")
        self.assertEqual(sorted(path.name for path in self.forge_dir.iterdir()), ["release", "venv"])
        self.assertFalse((self.forge_dir / "venv.old").exists())

    def test_a_failed_installation_of_ansible_keeps_the_environment_in_use(self):
        self.write_config()
        self.assertApplied(self.update())
        pins_file = self.forge_dir / "venv/.nebula-forge-pins"
        pins = pins_file.read_text()
        bumped = (forge_support.ROOT / "forge/requirements-ansible.txt").read_text() + "# bumped\n"
        result = self.update(self.make_archive("1.0.1-test", files={"forge/requirements-ansible.txt": bumped}),
                             FAKE_PIP_FAILS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula: error: Installing Ansible failed (exit code 1):", result.stderr)
        self.assertIn("DO NOT MATCH THE HASHES", result.stderr)
        self.assertEqual(pins_file.read_text(), pins)
        self.assertFalse((self.forge_dir / "venv.new").exists())
        self.assertEqual(self.state()["ansible"]["status"], "failed")
        self.assertNotIn("playbook", self.programs()[-1:])

    def test_installs_python3_venv_when_the_system_lacks_it(self):
        self.write_config()
        self.assertApplied(self.update(FAKE_NO_VENV_MODULE="1"))
        self.assertEqual(
            [call["argv"] for call in self.calls("apt-get")],
            [["-o", "DPkg::Lock::Timeout=900", "update"],
             ["-o", "DPkg::Lock::Timeout=900", "install", "-y", "--no-install-recommends", "python3-venv"]],
        )

    def test_refuses_without_a_configuration(self):
        self.config_path.unlink()
        result = self.update()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"nebula: error: no configuration of Nebula at {self.config_path}", result.stderr)
        self.assertNotIn("playbook", self.programs())
        self.assertFalse((self.forge_dir / "release").exists())

    def test_refuses_a_configuration_other_users_may_read(self):
        self.write_config()
        self.config_path.chmod(0o644)
        result = self.update()
        self.assertEqual(result.returncode, 1)
        self.assertIn("may be read by other users than root (mode 0644)", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_never_gives_a_secret_to_a_process_nor_to_its_files(self):
        self.write_config()
        self.assertApplied(self.update())
        written = {path: data for path, data in self.everything_written().items() if path != self.config_path}
        for name, secret in SECRETS.items():
            for call in self.calls():
                self.assertNotIn(secret, json.dumps(call), f"{name} reached {call['program']}")
            for path, data in written.items():
                self.assertNotIn(secret.encode(), data, f"{name} is in {path}")

    def test_ansible_gets_none_of_the_settings_of_ansible_or_python_of_the_caller(self):
        self.write_config()
        self.assertApplied(self.update(ANSIBLE_KEEP_REMOTE_FILES="1", ANSIBLE_LOG_PATH=str(self.root / "ansible.log"),
                                       ANSIBLE_DEBUG="1", PYTHONPATH=str(self.root / "elsewhere")))
        [playbook] = self.calls("playbook")
        self.assertEqual(
            sorted(playbook["env"]),
            ["ANSIBLE_COLLECTIONS_PATH", "ANSIBLE_COLLECTIONS_SCAN_SYS_PATH", "ANSIBLE_CONFIG", "PYTHONUNBUFFERED"],
        )

    def test_masks_a_secret_ansible_would_print(self):
        self.write_config()
        secret = SECRETS["nebula_cloudflare_dns_token"]
        result = self.update(FAKE_PLAYBOOK_ECHO=f"token={secret}")
        self.assertApplied(result)
        self.assertNotIn(secret, result.stdout)
        self.assertIn("TASK [something] token=********", result.stdout)

    def test_a_failed_application_says_so_and_runs_again(self):
        self.write_config()
        result = self.update(FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula: error: the roles were not all applied (exit code 2 of Ansible)", result.stderr)
        self.assertEqual(self.state()["apply"]["status"], "failed")
        again = self.update()
        self.assertApplied(again)
        self.assertIn("The previous application failed: everything is applied again.", again.stdout)

    def test_an_application_cut_short_runs_again_without_harm(self):
        self.write_config()
        archive = self.make_archive()
        cut = self.update(archive, FAKE_PLAYBOOK_KILL_FORGE="1")
        self.assertEqual(cut.returncode, -signal.SIGKILL)
        self.assertEqual(self.state()["apply"]["status"], "running")
        again = self.update(archive)
        self.assertApplied(again)
        self.assertRegex(again.stdout, r"The previous application, started at \S+Z, was cut: everything is applied again.")
        self.assertEqual(self.state()["apply"]["status"], "done")
        self.assertEqual(len(self.calls("pip")), 1)

    def test_a_forge_cut_while_unpacking_or_building_leaves_nothing_behind(self):
        self.write_config()
        archive = self.make_archive()
        self.assertApplied(self.update(archive))
        # Cut while unpacking, between the two renames of a release, while building an environment, and between the
        # two renames of an environment.
        (self.forge_dir / ".release-cut/nebula-1.0.0-test").mkdir(parents=True)
        (self.forge_dir / ".release-renaming").mkdir()
        self.release().rename(self.forge_dir / ".release-renaming/previous")
        (self.forge_dir / "venv.new/bin").mkdir(parents=True)
        (self.forge_dir / "venv").rename(self.forge_dir / "venv.old")
        self.log.unlink()
        self.assertApplied(self.update(archive))
        # The release put back is the same archive: neither unpacked again nor the environment built again.
        self.assertEqual(self.programs(), ["playbook"])
        self.assertEqual(sorted(path.name for path in self.forge_dir.iterdir()), ["release", "venv"])

    def test_a_refused_archive_keeps_the_installed_release(self):
        self.write_config()
        self.assertApplied(self.update())
        before = sorted(path.relative_to(self.release()) for path in self.release().rglob("*"))
        result = self.update(self.make_archive("1.0.1-test", omit=["playbooks/site.yml"]))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(path.relative_to(self.release()) for path in self.release().rglob("*")), before)
        self.assertEqual(sorted(path.name for path in self.forge_dir.iterdir()), ["release", "venv"])

    def test_replaces_a_release_the_bootstrap_unpacked(self):
        """The bootstrap (#245) unpacks a verified archive in /opt/nebula-forge/release, without the mark of the
        archive: the Forge unpacks its archive in its place."""
        self.release().mkdir(parents=True)
        (self.release() / "VERSION").write_text("1.0.0-rc.1\n")
        self.write_config()
        self.assertApplied(self.update())
        self.assertEqual((self.release() / "VERSION").read_text(), "1.0.0-test\n")

    def test_refuses_while_another_forge_runs(self):
        self.write_config()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.state_path.parent / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.update()
        self.assertEqual(result.returncode, 1)
        self.assertIn("another nebula command of the base is running on this server", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_keeps_its_state_for_root_alone(self):
        self.write_config()
        self.assertApplied(self.update())
        for path, mode in ((self.state_path, 0o600), (self.state_path.parent, 0o700),
                           (self.config_path, 0o600), (self.config_path.parent, 0o700)):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode, path)

    def refused_archive(self, result, says):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(says, result.stderr)
        self.assertFalse((self.forge_dir / "release").exists())
        self.assertNotIn("playbook", self.programs())

    def test_refuses_an_archive_that_writes_out_of_its_folder(self):
        self.write_config()
        escape = tarfile.TarInfo("nebula-1.0.0-test/../../../escaped")
        self.refused_archive(self.update(self.make_archive(members=[(escape, b"x")])), "cannot be unpacked")
        self.assertFalse((self.root / "escaped").exists())
        self.assertEqual([path.name for path in self.forge_dir.iterdir()], [])

    def test_refuses_an_archive_with_a_link_out_of_its_folder(self):
        self.write_config()
        link = tarfile.TarInfo("nebula-1.0.0-test/roles/outside")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc"
        self.refused_archive(self.update(self.make_archive(members=[(link, b"")])), "cannot be unpacked")

    def test_refuses_an_archive_that_is_not_one_release_folder(self):
        self.write_config()
        other = tarfile.TarInfo("elsewhere/file")
        self.refused_archive(self.update(self.make_archive(members=[(other, b"x")])),
                             "it must hold one folder, nebula-<version>/")

    def test_refuses_an_archive_without_the_playbook(self):
        self.write_config()
        self.refused_archive(self.update(self.make_archive(omit=["playbooks/site.yml"])),
                             "is not a release of Nebula: it lacks playbooks/site.yml")
        self.assertEqual([path.name for path in self.forge_dir.iterdir()], [])

    def test_refuses_what_is_not_an_archive(self):
        self.write_config()
        junk = self.root / "junk.tar.gz"
        junk.write_bytes(b"not an archive")
        self.refused_archive(self.update(junk), "cannot be unpacked")
        self.refused_archive(self.update(self.root / "missing.tar.gz"), "is not a file")

    def test_takes_an_archive_or_a_check_not_both(self):
        result = self.forge("update", "--check", "--from", str(self.make_archive()))
        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed with argument", result.stderr)

    def test_the_checkup_runs_at_the_end_of_a_local_archive_too(self):
        self.write_config()
        result = self.update()
        self.assertApplied(result)
        self.assertLess(result.stdout.index("The base of the server is applied"), result.stdout.index("Checkup:"))
        self.assertEqual(self.state()["update"]["status"], "done")
        self.assertFalse(self.state()["update"]["verified"])

    def test_unpacks_the_release_for_root_without_special_bits(self):
        self.write_config()
        setuid = tarfile.TarInfo("nebula-1.0.0-test/forge/setuid")
        setuid.mode = 0o4777
        self.assertApplied(self.update(self.make_archive(members=[(setuid, b"#!/bin/sh\n")])))
        self.assertEqual(stat.S_IMODE((self.release() / "forge/setuid").stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(self.release().stat().st_mode), 0o755)
        self.assertTrue(os.access(self.release() / "forge/bin/nebula-forge", os.X_OK))


MIGRATION = '''
import json, os, pathlib, signal

WHEN = "{when}"
EXPLANATION = "The Forge notes that {name} ran."


def run(ctx):
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(json.dumps({{"program": "{name}", "argv": [str(ctx.resuming)], "cwd": str(ctx.release)}}) + "\\n")
    marker = pathlib.Path(os.environ["FAKE_DIR"]) / "{name}-cut-once"
    if os.environ.get("FAKE_CUT_{name}") and not marker.exists():
        marker.touch()
        os.kill(os.getpid(), signal.SIGKILL)
'''


def migration(name, when):
    return {f"forge/nebula_forge/migrations/{name}.py": MIGRATION.format(name=name, when=when)}


class UpdateInItsSession(ForgeUpdateTest):
    """The application runs in a service of root, in a terminal of its own (session.py, as nebula install): the SSH
    session of the owner cut by a role (WireGuard, sshd) never cuts Ansible, and sudo nebula update comes back to it."""

    def setUp(self):
        super().setUp()
        del self.env["NEBULA_FORGE_FOREGROUND"]
        self.env["NEBULA_FORGE_RUN_DIR"] = str(self.root / "run")
        self.addCleanup(self.stop_service)

    def stop_service(self):
        pid = self.root / "run/update.pid"
        if pid.exists():
            try:
                os.kill(int(pid.read_text()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass

    def test_applies_in_a_service_of_root_whose_terminal_is_the_command(self):
        self.write_config()
        result = self.update(FAKE_PLAYBOOK_CHANGED="2")
        output = (result.stdout + result.stderr).replace("\r\n", "\n")
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("The base of the server is applied: 2 changed.", output)
        self.assertIn(f"Checkup: {len(doctor.CHECKS)} passed", output)
        [started] = self.calls("systemd-run")
        self.assertIn("--unit=nebula-forge-update", started["argv"])
        self.assertEqual(started["argv"][-2:], ["session", "update"])
        command = started["argv"][started["argv"].index("--") + 1:]
        self.assertEqual(command[1], "-I")
        self.assertEqual(pathlib.Path(command[2]).resolve(), (self.release() / "forge/bin/nebula-forge").resolve())
        self.assertEqual(self.state()["update"]["status"], "done")

    def test_goes_on_when_the_command_is_cut_and_the_same_command_comes_back_to_it(self):
        import subprocess
        import time

        self.write_config()
        go_on = self.root / "go-on"
        archive = self.make_archive()
        environment = {**self.env, "FAKE_PLAYBOOK_WAIT_FOR": str(go_on)}
        owner = subprocess.Popen([sys.executable, "-I", str(forge_support.FORGE), "update", "--from", str(archive)],
                                 cwd=self.root, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 60
        log = self.fake_dir / "service.log"
        while not any(call["argv"][:3] == ["-m", "ansible", "playbook"] for call in self.calls("playbook")) \
                and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.calls("playbook"), "the roles never started")
        owner.kill()  # the SSH session of the owner, cut by a role
        owner.wait(timeout=10)
        owner.stdin.close()
        owner.stdout.close()
        self.assertTrue((self.root / "run/update.sock").exists(), log.read_text() if log.exists() else "")
        go_on.touch()
        result = self.forge("update", input="")
        output = (result.stdout + result.stderr).replace("\r\n", "\n")
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("nebula: coming back to the update in progress.", output)
        self.assertIn("The base of the server is applied", output)
        self.assertEqual(len(self.calls("playbook")), 1, "the roles were applied once, never cut")
        self.assertEqual(self.state()["update"]["status"], "done")


class NewVersionTest(ForgeUpdateTest):
    """A server installed in INSTALLED, and GitHub with the versions each test publishes."""

    INSTALLED = "1.2.0"

    def setUp(self):
        super().setUp()
        self.start_github()
        self.install(self.INSTALLED)

    def install(self, version):
        """The server in version, as the bootstrap and a first application leave it."""
        result = self.forge("update", "--from", str(self.make_archive(version)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.log.unlink()

    def nebula_update(self, answers="", **env):
        return self.forge("update", input=answers, **env)

    def installed(self):
        return (self.release() / "VERSION").read_text().strip()

    def status(self):
        return json.loads(self.status_path.read_text())

    def assertUpdated(self, result, version):
        self.assertApplied(result)
        self.assertEqual(self.installed(), version)
        self.assertEqual((self.root / "etc/nebula/version").read_text().strip(), version)
        self.assertEqual(self.state()["update"]["status"], "done")
        self.assertEqual(self.state()["update"]["to"], version)

    def assertUnchanged(self, version=None):
        self.assertEqual(self.installed(), version or self.INSTALLED)
        self.assertNotIn("playbook", self.programs())


class Proposal(NewVersionTest):
    def test_shows_the_installed_and_the_proposed_versions_and_the_notes_before_asking(self):
        self.publish("1.2.0", notes="The first.")
        self.publish("1.3.0", notes="Adds the Charts.\n\x1b[31mA red line\x1b[0m")
        result = self.nebula_update("n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("Installed: Nebula 1.2.0", out)
        self.assertIn("Proposed:  Nebula 1.3.0, its attestation verified", out)
        self.assertIn("--- Nebula 1.3.0 · https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0", out)
        self.assertIn("    Adds the Charts.", out)
        # What GitHub sends never drives the terminal of root, nor its address.
        self.assertNotIn("\x1b", out)
        self.assertNotIn("elsewhere.example", out)
        self.assertNotIn("The first.", out)
        self.assertLess(out.index("Adds the Charts."), out.index("Update Nebula from 1.2.0 to 1.3.0? [y/N]"))
        self.assertLess(out.index("The attestation is verified."), out.index("Installed: Nebula 1.2.0"))
        self.assertIn("Nothing was changed.", out)
        self.assertUnchanged()
        self.assertNotIn("update", {step for step, entry in self.state().items() if entry["status"] != "done"})

    def test_applies_the_version_once_confirmed_then_runs_the_checkup(self):
        self.publish("1.3.0", notes="Adds the Charts.")
        result = self.nebula_update("y\n", FAKE_PLAYBOOK_CHANGED="4")
        self.assertUpdated(result, "1.3.0")
        self.assertIn("The base of the server is applied: 4 changed.", result.stdout)
        self.assertLess(result.stdout.index("Nebula 1.3.0 is installed."), result.stdout.index("Checkup:"))
        self.assertTrue(self.state()["update"]["verified"])
        self.assertEqual(self.state()["update"]["from_version"], "1.2.0")
        self.assertEqual(self.status()["version"], "1.3.0")
        self.assertIsNone(self.status()["update"]["available"])

    def test_refuses_an_archive_whose_attestation_does_not_match(self):
        self.publish("1.3.0", notes="Adds the Charts.")
        self.forge_attestation("1.3.0")
        result = self.nebula_update("y\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the attestation of nebula-1.3.0.tar.gz does not prove it was built from LuckyFox31/Nebula-forge "
                      "at the tag v1.3.0: refused", result.stderr)
        self.assertNotIn("Update Nebula from", result.stdout)
        self.assertUnchanged()
        self.assertNotIn("update", {step for step, entry in self.state().items() if entry["status"] != "done"})
        self.assertEqual([path.name for path in self.forge_dir.glob(".release-*")], [])

    def test_says_when_the_server_is_up_to_date(self):
        self.publish("1.2.0")
        result = self.nebula_update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Nebula 1.2.0 is up to date: no newer version is published for it.", result.stdout)
        self.assertEqual(self.gh_calls(), [])
        self.assertUnchanged()

    def test_reads_github_without_any_identity(self):
        self.publish("1.3.0")
        self.assertUpdated(self.nebula_update("y\n", GH_TOKEN="a-token", GITHUB_TOKEN="a-token"), "1.3.0")
        self.assertEqual([r["authorization"] for r in self.github.requests if r["authorization"]], [])
        [gh] = self.gh_calls()
        self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN"} & set(gh["env"]))

    def test_refuses_while_an_installation_is_in_progress(self):
        state = json.loads(self.state_path.read_text())
        state["steps"]["install"] = {"status": "running"}
        self.state_path.write_text(json.dumps(state))
        self.publish("1.3.0")
        result = self.nebula_update("y\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("an installation of Nebula is in progress on this server", result.stderr)
        self.assertUnchanged()

    def test_needs_an_answer(self):
        self.publish("1.3.0")
        result = self.nebula_update("")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no answer to the confirmation: nothing was changed", result.stderr)
        self.assertUnchanged()


class Versions(NewVersionTest):
    def test_skips_versions_within_a_major_and_shows_the_notes_of_each(self):
        for version in ("1.2.0", "1.3.0", "1.4.0", "1.4.1"):
            self.publish(version, notes=f"Notes of {version}.")
        result = self.nebula_update("y\n")
        self.assertUpdated(result, "1.4.1")
        out = result.stdout
        self.assertIn("It brings 3 versions; the notes of each follow, the newest first.", out)
        self.assertLess(out.index("Notes of 1.4.1."), out.index("Notes of 1.4.0."))
        self.assertLess(out.index("Notes of 1.4.0."), out.index("Notes of 1.3.0."))
        self.assertNotIn("Notes of 1.2.0.", out)
        # One download: the version proposed.
        [gh] = self.gh_calls()
        self.assertTrue(gh["argv"][2].endswith("nebula-1.4.1.tar.gz"))

    def test_never_proposes_a_pre_version_to_a_stable_server(self):
        self.publish("1.3.0-rc.1", notes="Notes of the pre-version.")
        result = self.nebula_update()
        self.assertIn("Nebula 1.2.0 is up to date", result.stdout)
        self.assertUnchanged()
        # Nor a version GitHub marks as a pre-version, whatever its number.
        self.publish("1.3.0", prerelease=True)
        self.assertIn("Nebula 1.2.0 is up to date", self.nebula_update().stdout)
        self.publish("1.2.1", notes="Notes of 1.2.1.")
        result = self.nebula_update("y\n")
        self.assertUpdated(result, "1.2.1")
        self.assertNotIn("Notes of the pre-version.", result.stdout)

    def test_a_server_in_a_pre_version_is_proposed_the_newer_ones(self):
        self.install("1.3.0-rc.1")
        self.publish("1.3.0-rc.1")
        self.publish("1.3.0-rc.2", notes="The second pre-version.")
        result = self.nebula_update("y\n")
        self.assertUpdated(result, "1.3.0-rc.2")
        self.assertIn("Proposed:  Nebula 1.3.0-rc.2 (a pre-version)", result.stdout)
        self.publish("1.3.0", notes="The version.")
        self.assertUpdated(self.nebula_update("y\n"), "1.3.0")

    def test_a_major_version_says_what_it_asks_and_wants_its_number(self):
        self.install("1.4.1")
        self.publish("1.4.1")
        upgrading = ("# Updating Nebula\n\n## 2\n\nMove the backups to a bucket of their own first.\n\n"
                     "## 3\n\nSomething for later.\n")
        self.publish("2.0.0", notes="A new major.", files={"UPGRADING.md": upgrading})
        refused = self.nebula_update("y\n")
        self.assertEqual(refused.returncode, 0, refused.stderr)
        self.assertIn("Nebula 2.0.0 is a new major version: it asks for an action of yours.", refused.stdout)
        self.assertIn("    Move the backups to a bucket of their own first.", refused.stdout)
        self.assertNotIn("Something for later.", refused.stdout)
        self.assertIn("Type 2.0.0 to update to this major version, anything else to stop", refused.stdout)
        self.assertIn("Nothing was changed.", refused.stdout)
        self.assertUnchanged("1.4.1")
        self.assertUpdated(self.nebula_update("2.0.0\n"), "2.0.0")

    def test_a_major_version_without_its_section_sends_to_its_notes(self):
        self.install("1.4.1")
        self.publish("2.0.0")
        result = self.nebula_update("n\n")
        self.assertIn("Its archive says nothing of it: read its notes, on "
                      "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v2.0.0, before updating.", result.stdout)
        self.assertUnchanged("1.4.1")

    def test_a_new_major_waits_for_the_last_version_of_the_major(self):
        self.publish("1.3.0", notes="Notes of 1.3.0.")
        self.publish("2.0.0", notes="Notes of 2.0.0.")
        result = self.nebula_update("y\n")
        self.assertUpdated(result, "1.3.0")
        self.assertNotIn("Notes of 2.0.0.", result.stdout)
        self.assertIn("Nebula 2.0.0 is published too: once this update is applied, sudo nebula update proposes it.",
                      result.stdout)
        # The Observatory says it next.
        self.assertEqual(self.status()["update"]["available"],
                         {"version": "2.0.0", "major": True, "prerelease": False,
                          "url": "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v2.0.0"})
        self.assertIn("Nebula 2.0.0 is a new major version", self.nebula_update("n\n").stdout)

    def test_never_skips_a_major(self):
        self.install("1.4.1")
        self.publish("2.0.0")
        self.publish("2.1.0")
        self.publish("3.0.0")
        result = self.nebula_update("n\n")
        self.assertIn("Proposed:  Nebula 2.1.0", result.stdout)
        self.assertIn("Nebula 3.0.0 is published too", result.stdout)


class Migrations(NewVersionTest):
    def test_the_new_version_plays_its_migrations_around_its_roles(self):
        files = {**migration("m9001_before", "before-roles"), **migration("m9002_after", "after-roles")}
        self.assertFalse((ROOT / "forge/nebula_forge/migrations/m9001_before.py").exists())
        self.publish("1.3.0", files=files)
        result = self.nebula_update("y\n")
        self.assertUpdated(result, "1.3.0")
        self.assertEqual([p for p in self.programs() if p in ("m9001_before", "playbook", "m9002_after")],
                         ["m9001_before", "playbook", "m9002_after"])
        self.assertIn("Migration m9001_before: The Forge notes that m9001_before ran.", result.stdout)
        self.assertEqual(self.calls("m9001_before")[0]["cwd"], str(self.release()))
        self.assertEqual(self.state()["migration:m9001_before"]["status"], "done")
        # A migration done is never played again, by a later version that still holds it.
        self.log.unlink()
        self.publish("1.3.1", files=files)
        self.assertUpdated(self.nebula_update("y\n"), "1.3.1")
        self.assertEqual(self.calls("m9001_before"), [])
        self.assertEqual(self.calls("m9002_after"), [])

    def test_a_local_archive_plays_its_migrations_too(self):
        archive = self.make_archive("1.2.1-test", files=migration("m9001_before", "before-roles"))
        self.assertApplied(self.update(archive))
        self.assertEqual(len(self.calls("m9001_before")), 1)


class Resume(NewVersionTest):
    def test_an_update_cut_in_a_migration_goes_on_without_asking_again(self):
        self.publish("1.3.0", files=migration("m9001_before", "before-roles"))
        cut = self.nebula_update("y\n", FAKE_CUT_m9001_before="1")
        self.assertEqual(cut.returncode, -signal.SIGKILL)
        self.assertEqual(self.state()["update"]["status"], "running")
        self.assertEqual(self.state()["migration:m9001_before"]["status"], "running")
        again = self.nebula_update("", FAKE_CUT_m9001_before="1")
        self.assertUpdated(again, "1.3.0")
        self.assertRegex(again.stdout, r"The update of Nebula from 1\.2\.0 to 1\.3\.0, started at \S+Z, was cut: it goes "
                                       r"on, without asking again\.")
        self.assertNotIn("Update Nebula from", again.stdout)
        self.assertIn("Migration m9001_before (taken up again):", again.stdout)
        self.assertEqual([call["argv"] for call in self.calls("m9001_before")], [["False"], ["True"]])
        # Its release was in place: neither downloaded nor checked again.
        self.assertEqual(len(self.gh_calls()), 1)

    def test_an_update_cut_while_applying_the_roles_goes_on(self):
        self.publish("1.3.0")
        cut = self.nebula_update("y\n", FAKE_PLAYBOOK_KILL_FORGE="1")
        self.assertEqual(cut.returncode, -signal.SIGKILL)
        again = self.nebula_update("")
        self.assertUpdated(again, "1.3.0")
        self.assertIn("The previous application, started at", again.stdout)

    def test_a_failed_update_is_taken_up_again(self):
        self.publish("1.3.0")
        failed = self.nebula_update("y\n", FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(self.state()["update"]["status"], "failed")
        self.assertEqual(self.installed(), "1.3.0")
        # A newer version published since changes nothing: the update goes on to the version confirmed.
        self.publish("1.4.0")
        again = self.nebula_update("")
        self.assertUpdated(again, "1.3.0")
        self.assertIn("to 1.3.0, started at", again.stdout)
        self.assertIn("failed: it goes on, without asking again.", again.stdout)

    def test_an_update_cut_before_its_release_was_in_place_downloads_and_checks_it_again(self):
        self.publish("1.3.0")
        state = json.loads(self.state_path.read_text())
        state["steps"]["update"] = {"status": "running", "from_version": "1.2.0", "to": "1.3.0", "verified": True,
                                    "next": None, "started_at": "2026-11-28T10:00:00Z"}
        self.state_path.write_text(json.dumps(state))
        self.assertUpdated(self.nebula_update(""), "1.3.0")
        self.assertEqual(len(self.gh_calls()), 1)

    def test_a_local_archive_cut_is_applied_again_by_hand(self):
        archive = self.make_archive("1.2.1-test")
        cut = self.update(archive, FAKE_PLAYBOOK_KILL_FORGE="1")
        self.assertEqual(cut.returncode, -signal.SIGKILL)
        result = self.nebula_update("")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"the update to 1.2.1-test from a local archive did not finish: run sudo nebula update --from "
                      f"{archive} again", result.stderr)
        self.assertApplied(self.update(archive))

    def test_the_checkup_failing_is_said_once_the_update_is_applied(self):
        self.publish("1.3.0")
        self.write("etc/ufw/ufw.conf", "ENABLED=no\n")
        result = self.nebula_update("y\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Failed: firewall.", result.stdout)
        self.assertIn("nebula: error: Nebula 1.3.0 is installed, but a check of the Checkup above fails", result.stderr)
        self.assertEqual(self.state()["update"]["status"], "done")
        self.assertEqual(self.installed(), "1.3.0")


class Check(NewVersionTest):
    def check(self):
        return self.forge("update", "--check")

    def test_notes_the_version_for_the_observatory_and_installs_nothing(self):
        self.publish("1.3.0")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Nebula 1.3.0 is available: sudo nebula update installs it, once you confirm.", result.stdout)
        status = self.status()
        self.assertEqual(status["forge_status"], 1)
        self.assertEqual(status["version"], "1.2.0")
        self.assertEqual(status["update"]["available"],
                         {"version": "1.3.0", "major": False, "prerelease": False,
                          "url": "https://github.com/LuckyFox31/Nebula-forge/releases/tag/v1.3.0"})
        self.assertIsNone(status["update"]["error"])
        self.assertRegex(status["update"]["checked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(stat.S_IMODE(self.status_path.stat().st_mode), 0o644)
        self.assertEqual(self.gh_calls(), [])
        self.assertEqual(self.programs(), [])
        self.assertUnchanged()
        for secret in SECRETS.values():
            self.assertNotIn(secret, self.status_path.read_text())

    def test_a_major_version_is_noted_as_one(self):
        self.install("1.4.1")
        self.publish("2.0.0")
        self.assertEqual(self.check().returncode, 0)
        self.assertTrue(self.status()["update"]["available"]["major"])

    def test_notes_nothing_for_a_server_up_to_date_or_a_pre_version(self):
        self.publish("1.3.0-rc.1")
        result = self.check()
        self.assertIn("Nebula 1.2.0 is up to date.", result.stdout)
        self.assertIsNone(self.status()["update"]["available"])

    def test_keeps_what_it_knew_when_github_cannot_be_read(self):
        self.publish("1.3.0")
        self.check()
        self.route_releases(status=500)
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("GitHub answered 500", result.stderr)
        self.assertEqual(self.status()["update"]["available"]["version"], "1.3.0")
        self.assertIn("GitHub answered 500", self.status()["update"]["error"])

    def test_waits_for_an_update_in_progress(self):
        self.publish("1.3.0")
        self.nebula_update("y\n", FAKE_PLAYBOOK_FAILS="1")
        result = self.check()
        self.assertEqual(result.returncode, 0)
        self.assertIn("An installation or an update of Nebula is in progress", result.stdout)

    def test_needs_root(self):
        self.publish("1.3.0")
        before = self.status_path.read_text()
        result = self.forge("update", "--check", NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.status_path.read_text(), before)
        self.assertEqual(self.github.requests, [])


if __name__ == "__main__":
    unittest.main()
