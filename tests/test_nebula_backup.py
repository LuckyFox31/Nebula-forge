"""Tests of nebula-backup (roles/backup/files/nebula-backup), called as a command.

restic is replaced by a fake one, first on the PATH, that records each call (arguments and the
environment restic reads) and keeps a copy of the files it backs up, to restore them. The real
restic, with a real repository, is checked on the server by the verification playbook.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

BACKUP = pathlib.Path(__file__).parent.parent / "roles/backup/files/nebula-backup"
PASSWORD = "Rk3_pW9-restic-password-zQ7mL2xV"
ACCESS_KEY_ID = "AKIDNEBULATEST01"
SECRET_ACCESS_KEY = "s3cr3t/Key+NebulaTest0123456789abcdef"

# Records the call, then behaves as told by the files next to its log:
#   exit-<command>    exit with this code for this command (backup, forget, cat, init, restore...)
#   snapshot/         the files of the last backup, restored from there
#   snapshots.json    what snapshots --json prints (no snapshot when missing)
FAKE_RESTIC = textwrap.dedent(f"""\
    #!{sys.executable}
    import json, os, pathlib, shutil, sys
    folder = pathlib.Path(os.environ["FAKE_RESTIC_FOLDER"])
    arguments = sys.argv[1:]
    command = arguments[0]
    keys = ["RESTIC_REPOSITORY", "RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
            "AWS_DEFAULT_REGION", "RESTIC_CACHE_DIR"]
    with open(folder / "calls.jsonl", "a") as log:
        log.write(json.dumps({{"arguments": arguments, "env": {{k: os.environ.get(k) for k in keys}}}}) + "\\n")
    code = folder / f"exit-{{command}}"
    if code.exists():
        print(f"restic {{command}} failed", file=sys.stderr)
        sys.exit(int(code.read_text()))
    snapshot = folder / "snapshot"
    if command == "backup":
        shutil.rmtree(snapshot, ignore_errors=True)
        for path in arguments[1:]:
            if not path.startswith("-") and os.path.isfile(path):
                copy = snapshot / path.lstrip("/")
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, copy)
    elif command == "restore":
        if "--include" in arguments and "--exclude" in arguments:
            print("Fatal: exclude and include patterns are mutually exclusive", file=sys.stderr)
            sys.exit(1)
        target = pathlib.Path(arguments[arguments.index("--target") + 1])
        includes = [arguments[i + 1] for i, argument in enumerate(arguments) if argument == "--include"]
        for include in includes:
            source = snapshot / include.lstrip("/")
            restored = target / include.lstrip("/")
            if source.is_dir():
                shutil.copytree(source, restored, dirs_exist_ok=True)
            elif source.is_file():
                restored.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, restored)
    elif command == "snapshots":
        listing = folder / "snapshots.json"
        print(listing.read_text() if listing.exists() else "[]")
    """)


class NebulaBackupTest(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        restic = self.bin / "restic"
        restic.write_text(FAKE_RESTIC)
        restic.chmod(0o755)
        self.restic = self.folder / "restic"
        self.restic.mkdir()

        self.protos = self.folder / "protos"
        (self.protos / "shop/node_modules/react").mkdir(parents=True)
        (self.protos / "shop/index.js").write_text("console.log('shop')\n")
        self.claude = self.folder / "claude"
        self.claude.mkdir()
        self.claude_json = self.folder / "claude.json"
        self.claude_json.write_text("{}\n")
        self.volumes = self.folder / "volumes"
        for volume in ["shop_cache", "shop_db", "a" * 64, "shop_node_modules", "shop_venv"]:
            (self.volumes / volume / "_data").mkdir(parents=True)
        (self.volumes / "metadata.db").write_text("")
        self.state = self.folder / "state"
        # A server in service: restored, or installed on an empty repository. Tests of a new server
        # remove the mark.
        self.state.mkdir()
        self.in_service_mark = self.state / "in-service"
        self.in_service_mark.touch()
        self.configure()

    def configure(self, region="gra"):
        self.config = self.folder / "backup.conf"
        self.config.write_text(textwrap.dedent(f"""\
            [backup]
            repository = s3:https://s3.gra.io.cloud.ovh.net/nebula-backups
            region = {region}
            password = {PASSWORD}
            aws_access_key_id = {ACCESS_KEY_ID}
            aws_secret_access_key = {SECRET_ACCESS_KEY}
            paths = {self.protos} {self.claude} {self.claude_json} {self.folder / "missing"}
            docker_volumes_dir = {self.volumes}
            excludes = node_modules venv .cache .next {self.claude}/.credentials.json
            tag = nebula
            keep_daily = 7
            keep_weekly = 4
            keep_monthly = 6
            state_dir = {self.state}
            cache_dir = {self.folder / "cache"}
            restore_excludes = {self.protos}/nebula-verify-backup
            """))

    def backup(self, *arguments):
        return subprocess.run(
            [sys.executable, BACKUP, *arguments], capture_output=True, text=True,
            env={
                **{key: value for key, value in os.environ.items() if key != "AWS_DEFAULT_REGION"},
                "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                "NEBULA_BACKUP_CONFIG": str(self.config),
                "FAKE_RESTIC_FOLDER": str(self.restic),
            },
        )

    def calls(self):
        log = self.restic / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def commands(self):
        return [call["arguments"][0] for call in self.calls()]

    def restic_fails(self, command, code=1):
        (self.restic / f"exit-{command}").write_text(str(code))

    def new_server(self, snapshots=()):
        """A server just installed, on a repository holding these snapshot ids."""
        self.in_service_mark.unlink()
        (self.restic / "snapshots.json").write_text(json.dumps([{"short_id": snapshot} for snapshot in snapshots]))

    def backed_up_paths(self):
        [backup] = [call for call in self.calls() if call["arguments"][0] == "backup"]
        arguments = backup["arguments"]
        paths, index = [], 1
        while index < len(arguments):
            if arguments[index] in ("--tag", "--exclude"):
                index += 2
            elif arguments[index].startswith("-"):
                index += 1
            else:
                paths.append(arguments[index])
                index += 1
        return arguments, paths

    # --- run ---------------------------------------------------------------

    def test_backs_up_the_paths_the_witness_and_the_named_volumes(self):
        result = self.backup("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        _, paths = self.backed_up_paths()
        self.assertEqual(paths, [
            str(self.protos), str(self.claude), str(self.claude_json),
            str(self.volumes / "shop_cache/_data"), str(self.volumes / "shop_db/_data"),
            str(self.state / "witness"),
        ])

    def test_leaves_out_anonymous_volumes_and_volumes_named_after_dependencies(self):
        self.backup("run")
        _, paths = self.backed_up_paths()
        self.assertFalse([path for path in paths if "a" * 64 in path or "node_modules" in path or "venv" in path])

    # .cache leaves out a folder named .cache, never a volume named shop_cache (a Redis, say).
    def test_a_dotted_exclusion_leaves_no_volume_out(self):
        result = self.backup("run")
        _, paths = self.backed_up_paths()
        self.assertIn(str(self.volumes / "shop_cache/_data"), paths)

    def test_tells_which_volumes_it_leaves_out(self):
        result = self.backup("run")
        self.assertIn("shop_node_modules", result.stdout)
        self.assertIn("shop_venv", result.stdout)

    def test_a_missing_path_is_skipped(self):
        self.backup("run")
        _, paths = self.backed_up_paths()
        self.assertNotIn(str(self.folder / "missing"), paths)

    def test_excludes_dependencies_and_build_caches(self):
        self.backup("run")
        arguments, _ = self.backed_up_paths()
        self.assertIn("--exclude-caches", arguments)
        excluded = [arguments[i + 1] for i, argument in enumerate(arguments) if argument == "--exclude"]
        self.assertEqual(excluded, ["node_modules", "venv", ".cache", ".next", f"{self.claude}/.credentials.json"])
        self.assertEqual(arguments[arguments.index("--tag") + 1], "nebula")

    def test_writes_a_new_witness_readable_by_root_only_at_every_run(self):
        self.backup("run")
        witness = self.state / "witness"
        first = witness.read_text()
        self.assertEqual(witness.stat().st_mode & 0o777, 0o600)
        self.backup("run")
        self.assertNotEqual(witness.read_text(), first)

    def test_forgets_old_snapshots_after_a_successful_backup(self):
        result = self.backup("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.commands(), ["backup", "forget"])
        forget = self.calls()[1]["arguments"]
        self.assertEqual(forget, [
            "forget", "--tag", "nebula", "--group-by", "tags",
            "--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "6", "--prune",
        ])

    def test_a_failed_backup_fails_and_forgets_nothing(self):
        self.restic_fails("backup", 3)
        result = self.backup("run")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), ["backup"])
        self.assertIn("restic backup failed", result.stderr)

    def test_a_failed_forget_fails(self):
        self.restic_fails("forget")
        self.assertNotEqual(self.backup("run").returncode, 0)

    def test_gives_the_repository_and_the_secrets_to_restic_in_its_environment_only(self):
        self.backup("run")
        for call in self.calls():
            self.assertEqual(call["env"], {
                "RESTIC_REPOSITORY": "s3:https://s3.gra.io.cloud.ovh.net/nebula-backups",
                "RESTIC_PASSWORD": PASSWORD,
                "AWS_ACCESS_KEY_ID": ACCESS_KEY_ID,
                "AWS_SECRET_ACCESS_KEY": SECRET_ACCESS_KEY,
                "AWS_DEFAULT_REGION": "gra",
                "RESTIC_CACHE_DIR": str(self.folder / "cache"),
            })
            for secret in (PASSWORD, SECRET_ACCESS_KEY):
                self.assertNotIn(secret, " ".join(call["arguments"]))

    # Without a region, restic signs for us-east-1, which most storages but AWS refuse.
    def test_an_empty_region_leaves_the_region_to_restic(self):
        self.configure(region="")
        self.backup("run")
        self.assertIsNone(self.calls()[0]["env"]["AWS_DEFAULT_REGION"])

    def test_never_shows_the_secrets(self):
        self.restic_fails("backup")
        result = self.backup("run")
        for secret in (PASSWORD, SECRET_ACCESS_KEY):
            self.assertNotIn(secret, result.stdout + result.stderr)

    # --- init --------------------------------------------------------------

    def test_init_creates_the_repository_when_it_does_not_exist(self):
        self.restic_fails("cat", 10)
        result = self.backup("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "created")
        self.assertEqual(self.commands(), ["cat", "init"])

    def test_init_keeps_an_existing_repository(self):
        result = self.backup("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "exists")
        self.assertEqual(self.commands(), ["cat"])

    # A wrong password (12) or an unreachable repository must not create a second repository.
    def test_init_fails_when_the_repository_cannot_be_read(self):
        self.restic_fails("cat", 12)
        result = self.backup("init")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), ["cat"])

    # --- a new server ----------------------------------------------------------

    # A rebuilt server must not back itself up, empty, over the backups of the previous one: the
    # retention would forget them before they are restored.
    def test_a_new_server_on_a_repository_with_snapshots_backs_nothing_up_and_forgets_nothing(self):
        self.new_server(snapshots=["b008c23f"])
        result = self.backup("run")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), ["snapshots"])
        self.assertIn("nebula-backup restore", result.stderr)
        self.assertIn("nebula-backup start-fresh", result.stderr)
        self.assertFalse(self.in_service_mark.exists())

    def test_lists_the_snapshots_of_nebula_only(self):
        self.new_server()
        self.backup("run")
        self.assertEqual(self.calls()[0]["arguments"], ["snapshots", "--tag", "nebula", "--json"])

    def test_a_new_server_on_an_empty_repository_backs_up_and_is_marked_in_service(self):
        self.new_server()
        result = self.backup("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.commands(), ["snapshots", "backup", "forget"])
        self.assertTrue(self.in_service_mark.exists())

    def test_a_server_in_service_does_not_list_the_snapshots(self):
        self.backup("run")
        self.assertEqual(self.commands(), ["backup", "forget"])

    def test_a_new_server_fails_when_the_snapshots_cannot_be_listed(self):
        self.new_server()
        self.restic_fails("snapshots")
        self.assertNotEqual(self.backup("run").returncode, 0)
        self.assertEqual(self.commands(), ["snapshots"])

    # --- state -----------------------------------------------------------------

    def test_state_of_a_server_in_service(self):
        result = self.backup("state")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "in-service")
        self.assertEqual(self.commands(), [])

    def test_state_of_a_new_server_on_an_empty_repository(self):
        self.new_server()
        self.assertEqual(self.backup("state").stdout.strip(), "new")

    def test_state_of_a_new_server_waiting_for_its_restoration(self):
        self.new_server(snapshots=["b008c23f"])
        self.assertEqual(self.backup("state").stdout.strip(), "awaiting-restore")

    # --- restore ---------------------------------------------------------------

    def test_restore_puts_the_paths_of_a_snapshot_back_in_place_and_marks_the_server_in_service(self):
        self.backup("run")
        self.new_server(snapshots=["b008c23f"])
        self.claude_json.write_text('{"of": "the new server"}\n')
        result = self.backup("restore", "b008c23f")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.claude_json.read_text(), "{}\n")
        self.assertTrue(self.in_service_mark.exists())
        restore = self.calls()[-1]["arguments"]
        self.assertEqual(restore[:4], ["restore", "b008c23f", "--target", "/"])
        includes = [restore[i + 1] for i, argument in enumerate(restore) if argument == "--include"]
        self.assertEqual(includes, [str(self.protos), str(self.claude), str(self.claude_json), str(self.folder / "missing")])

    def snapshot_holds(self, path, content):
        copy = self.restic / "snapshot" / str(path).lstrip("/")
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(content)

    # The test Proto of the verification playbook is in the snapshot of its backup: never brought back.
    def test_restore_leaves_out_the_test_proto_of_the_verification(self):
        self.snapshot_holds(self.protos / "nebula-verify-backup/kept.txt", "test\n")
        self.snapshot_holds(self.protos / "blog/index.html", "blog\n")
        self.new_server(snapshots=["b008c23f"])
        result = self.backup("restore", "b008c23f")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.protos / "blog/index.html").read_text(), "blog\n")
        self.assertFalse((self.protos / "nebula-verify-backup").exists())

    def test_a_failed_restore_still_leaves_out_the_test_proto(self):
        self.snapshot_holds(self.protos / "nebula-verify-backup/kept.txt", "test\n")
        self.new_server(snapshots=["b008c23f"])
        fake = self.bin / "restic"
        fake.write_text(fake.read_text() + "if command == 'restore':\n    sys.exit(1)\n")
        self.assertNotEqual(self.backup("restore", "b008c23f").returncode, 0)
        self.assertFalse((self.protos / "nebula-verify-backup").exists())

    # Removed as root after a restoration: only absolute paths under what is backed up.
    def test_restore_excludes_outside_the_backed_up_paths_are_refused(self):
        for exclude in ["nebula-verify-backup", str(self.folder / "elsewhere"), "/"]:
            text = self.config.read_text()
            self.config.write_text("\n".join(
                f"restore_excludes = {exclude}" if line.startswith("restore_excludes") else line
                for line in text.splitlines()) + "\n")
            result = self.backup("restore", "latest")
            self.assertNotEqual(result.returncode, 0, exclude)
            self.assertIn("restore_excludes", result.stderr)
            self.assertNotIn("restore", self.commands(), exclude)

    # A verification running meanwhile: its test Proto is not removed.
    def test_restore_does_not_remove_a_test_proto_that_was_there_before(self):
        (self.protos / "nebula-verify-backup").mkdir()
        (self.protos / "nebula-verify-backup/kept.txt").write_text("running\n")
        self.snapshot_holds(self.protos / "nebula-verify-backup/kept.txt", "test\n")
        self.new_server(snapshots=["b008c23f"])
        self.backup("restore", "b008c23f")
        self.assertTrue((self.protos / "nebula-verify-backup").exists())

    def test_restore_without_exclusions_in_the_settings(self):
        text = self.config.read_text()
        self.config.write_text("\n".join(line for line in text.splitlines() if not line.startswith("restore_excludes")))
        self.snapshot_holds(self.protos / "nebula-verify-backup/kept.txt", "test\n")
        self.new_server(snapshots=["b008c23f"])
        result = self.backup("restore", "b008c23f")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.protos / "nebula-verify-backup/kept.txt").exists())

    def test_a_failed_restore_leaves_the_server_waiting(self):
        self.new_server(snapshots=["b008c23f"])
        self.restic_fails("restore")
        self.assertNotEqual(self.backup("restore", "b008c23f").returncode, 0)
        self.assertFalse(self.in_service_mark.exists())

    def test_restore_needs_a_snapshot(self):
        result = self.backup("restore")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), [])

    # --- start-fresh -----------------------------------------------------------

    def test_start_fresh_marks_the_server_in_service_without_restoring(self):
        self.new_server(snapshots=["b008c23f"])
        result = self.backup("start-fresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.in_service_mark.exists())
        self.assertEqual(self.commands(), [])
        self.assertEqual(self.backup("run").returncode, 0)

    # --- restore-test --------------------------------------------------------

    def test_restore_test_restores_the_witness_of_the_latest_snapshot_identical(self):
        self.backup("run")
        result = self.backup("restore-test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("identical", result.stdout)
        restore = self.calls()[-1]["arguments"]
        self.assertEqual(restore[:4], ["restore", "latest", "--tag", "nebula"])
        self.assertEqual(restore[restore.index("--include") + 1], str(self.state / "witness"))

    def test_restore_test_fails_when_the_witness_differs_from_the_latest_snapshot(self):
        self.backup("run")
        (self.state / "witness").write_text("written by a backup that failed\n")
        result = self.backup("restore-test")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs", result.stderr)

    def test_restore_test_fails_when_restic_cannot_restore(self):
        self.backup("run")
        self.restic_fails("restore")
        self.assertNotEqual(self.backup("restore-test").returncode, 0)

    def test_restore_test_leaves_no_restored_file_behind(self):
        self.backup("run")
        temporary = self.folder / "tmp"
        temporary.mkdir()
        result = subprocess.run(
            [sys.executable, BACKUP, "restore-test"], capture_output=True, text=True,
            env={
                **os.environ, "TMPDIR": str(temporary),
                "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                "NEBULA_BACKUP_CONFIG": str(self.config), "FAKE_RESTIC_FOLDER": str(self.restic),
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(temporary.iterdir()), [])

    # --- restic --------------------------------------------------------------

    def test_runs_restic_with_the_settings_of_nebula(self):
        result = self.backup("restic", "snapshots", "--tag", "nebula")
        self.assertEqual(result.returncode, 0, result.stderr)
        [call] = self.calls()
        self.assertEqual(call["arguments"], ["snapshots", "--tag", "nebula"])
        self.assertEqual(call["env"]["RESTIC_PASSWORD"], PASSWORD)

    def test_restic_passes_its_exit_code_on(self):
        self.restic_fails("snapshots", 10)
        self.assertEqual(self.backup("restic", "snapshots").returncode, 10)

    # --- settings ------------------------------------------------------------

    def test_an_unreadable_configuration_is_explained(self):
        self.config = self.folder / "missing.conf"
        result = self.backup("run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
