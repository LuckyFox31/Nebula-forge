"""Tests of sudo nebula update --from <archive>: the roles applied on the server, in a local connection, from its
configuration, by an Ansible the Forge pins in its own environment (ADR 0038, #244).

The Forge runs as a command (tests/forge_support.py): a fake Python of the system builds a fake environment, whose
Python plays pip, ansible-galaxy and ansible-playbook and notes what it is given. Real Ansible is never run here: that
the roles reach changed=0 on a second run is proven on a real server (#256).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import fcntl
import io
import json
import os
import signal
import stat
import sys
import tarfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))

import forge_support  # noqa: E402
from forge_support import SECRETS, ForgeTest  # noqa: E402


class UpdateTest(ForgeTest):
    def update(self, archive=None, **env):
        return self.forge("update", "--from", str(archive or self.make_archive()), **env)

    def assertApplied(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("The base of the server is applied", result.stdout)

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
                         {"release": "done", "ansible": "done", "apply": "done"})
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

    def test_needs_an_archive(self):
        result = self.forge("update")
        self.assertEqual(result.returncode, 2)
        self.assertIn("the following arguments are required: --from", result.stderr)

    def test_unpacks_the_release_for_root_without_special_bits(self):
        self.write_config()
        setuid = tarfile.TarInfo("nebula-1.0.0-test/forge/setuid")
        setuid.mode = 0o4777
        self.assertApplied(self.update(self.make_archive(members=[(setuid, b"#!/bin/sh\n")])))
        self.assertEqual(stat.S_IMODE((self.release() / "forge/setuid").stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(self.release().stat().st_mode), 0o755)
        self.assertTrue(os.access(self.release() / "forge/bin/nebula-forge", os.X_OK))


if __name__ == "__main__":
    unittest.main()
