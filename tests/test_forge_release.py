"""Tests of the versions of Nebula (ADR 0040, #245): the bootstrap pasted in SSH (forge/nebula_forge/release.py), the
build of the archive (scripts/build-release.py), the workflow that publishes it, and nebula --version.

The bootstrap runs as a command, root faked (os.geteuid), against a fake API of GitHub on the loopback address that
serves the releases and their files, with a fake gh that notes its arguments and its environment and answers what the
test writes beside it. The archive carries a fake Forge, which notes that it was opened. Nothing reaches GitHub nor
Sigstore.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import FakeGitHub  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RELEASE = ROOT / "forge/nebula_forge/release.py"
BUILD = ROOT / "scripts/build-release.py"
WORKFLOW = ROOT / ".github/workflows/release.yml"
CLI = ROOT / "roles/nebula_cli/files/nebula"
WARDEN = ROOT / "roles/warden/files/nebula-warden"
OBSERVATORY_VERSION = ROOT / "observatory/server/version.ts"
REPOSITORY = "LuckyFox31/Nebula-forge"

# The bootstrap with root faked: its own check of root (running_as_root) answers yes, the process stays unprivileged,
# so its variables of the tests are read (really_root is the real euid), and nothing else changes.
AS_ROOT = (
    "import importlib.machinery, importlib.util, sys\n"
    "path = sys.argv.pop(1)\n"
    "loader = importlib.machinery.SourceFileLoader('nebula_bootstrap', path)\n"
    "module = importlib.util.module_from_spec(importlib.util.spec_from_loader('nebula_bootstrap', loader))\n"
    "loader.exec_module(module)\n"
    "module.running_as_root = lambda: True\n"
    "sys.argv = ['nebula-bootstrap', *sys.argv[1:]]\n"
    "sys.exit(module.main(sys.argv[1:]))\n"
)

# A fake gh: notes its arguments and the names of its environment, answers what answer.json beside it says. Its
# environment is the one the bootstrap gives it, so it reads nothing else of the test.
FAKE_GH = """#!PYTHON
import json, os, pathlib, sys
here = pathlib.Path(__file__).parent
with open(here / "gh-calls.jsonl", "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "env": sorted(os.environ), "home": os.environ.get("HOME")}) + "\\n")
answer = json.loads((here / "answer.json").read_text())
sys.stdout.write(answer.get("stdout", ""))
sys.stderr.write(answer.get("stderr", ""))
sys.exit(answer.get("returncode", 0))
"""

# The Forge of the fake archive: notes that it was opened, and with what.
FAKE_FORGE = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_FORGE_LOG"], "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "file": __file__}) + "\\n")
print("forge opened")
"""


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def make_archive(path, version, top=None, files=None, extra=()):
    """A gzipped tar like those of the releases: nebula-<version>/ with VERSION and the Forge."""
    top = top or f"nebula-{version}"
    files = {"VERSION": f"{version}\n", "forge/bin/nebula-forge": FAKE_FORGE, "roles/base/tasks/main.yml": "---\n",
             **(files or {})}
    with tarfile.open(path, "w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            info.mode = 0o755 if name.endswith("nebula-forge") else 0o644
            info.uid, info.gid, info.uname, info.gname = 1001, 1001, "runner", "runner"
            tar.addfile(info, io.BytesIO(data))
        for name, text in extra:
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.github = FakeGitHub()
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        self.gh_dir = self.root / "gh"
        self.gh_dir.mkdir()
        self.gh = self.gh_dir / "gh"
        self.gh.write_text(FAKE_GH.replace("PYTHON", sys.executable))
        self.gh.chmod(0o755)
        self.release_dir = self.root / "opt/nebula-forge/release"
        self.forge_log = self.root / "forge.jsonl"
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "NEBULA_FORGE_GITHUB_API": self.github.url,
            "NEBULA_FORGE_GH": str(self.gh),
            "NEBULA_FORGE_RELEASE_DIR": str(self.release_dir),
            "FAKE_FORGE_LOG": str(self.forge_log),
            # Root has no identity on GitHub; a token that would be there anyway never reaches gh.
            "GH_TOKEN": "a-token-that-must-not-reach-gh",
            "TMPDIR": str(self.root),
            "NEBULA_FORGE_STATE": str(self.root / "var/lib/nebula-forge/state.json"),
            "NEBULA_FORGE_CONFIG": str(self.root / "etc/nebula/forge/config.json"),
        }

    # The release of a version on the fake GitHub, with its archive and the bundle of its attestation.
    def publish(self, version, prerelease=None, latest=False, archive=None, bundle=True, tag=None, **archive_options):
        path = self.root / f"published-{version}.tar.gz"
        if archive is None:
            make_archive(path, version, **archive_options)
        else:
            path.write_bytes(archive)
        name = f"nebula-{version}.tar.gz"
        assets = [{"name": name, "browser_download_url": f"{self.github.url}/download/v{version}/{name}"}]
        self.github.routes[f"/download/v{version}/{name}"] = (200, path.read_bytes())
        if bundle:
            assets.append({"name": f"{name}.sigstore.json",
                           "browser_download_url": f"{self.github.url}/download/v{version}/{name}.sigstore.json"})
            self.github.routes[f"/download/v{version}/{name}.sigstore.json"] = (200, b'{"mediaType": "bundle"}')
        release = {"tag_name": tag or f"v{version}", "prerelease": "-" in version if prerelease is None else prerelease,
                   "draft": False, "assets": assets}
        body = json.dumps(release).encode()
        self.github.routes[f"/repos/{REPOSITORY}/releases/tags/v{version}"] = (200, body)
        if latest:
            self.github.routes[f"/repos/{REPOSITORY}/releases/latest"] = (200, body)
        return path

    def certificate(self, version, **changes):
        tag = f"refs/tags/v{version}"
        certificate = {
            "issuer": "https://token.actions.githubusercontent.com",
            "sourceRepositoryURI": f"https://github.com/{REPOSITORY}",
            "sourceRepositoryRef": tag,
            "buildSignerURI": f"https://github.com/{REPOSITORY}/.github/workflows/release.yml@{tag}",
            "runnerEnvironment": "github-hosted",
        }
        certificate.update(changes)
        return certificate

    def attest(self, archive, version, returncode=0, stderr="", digest=None, **changes):
        """What gh answers: the verified attestation of the archive, changed as asked."""
        digest = digest or hashlib.sha256(pathlib.Path(archive).read_bytes()).hexdigest()
        verified = [{"attestation": {}, "verificationResult": {
            "signature": {"certificate": self.certificate(version, **changes)},
            "statement": {"subject": [{"name": f"nebula-{version}.tar.gz", "digest": {"sha256": digest}},
                                      {"name": "nebula-bootstrap.py", "digest": {"sha256": "0" * 64}}]},
        }}]
        answer = {"returncode": returncode, "stderr": stderr, "stdout": json.dumps(verified) if returncode == 0 else ""}
        (self.gh_dir / "answer.json").write_text(json.dumps(answer))

    def bootstrap(self, *arguments, as_root=True):
        command = [sys.executable, "-c", AS_ROOT, str(RELEASE), *arguments] if as_root else \
            [sys.executable, str(RELEASE), *arguments]
        return subprocess.run(command, capture_output=True, text=True, cwd=self.root, env=self.env, timeout=60)

    def gh_calls(self):
        path = self.gh_dir / "gh-calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def forge_calls(self):
        return [json.loads(line) for line in self.forge_log.read_text().splitlines()] if self.forge_log.exists() else []

    def assertRefused(self, result, *says):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Nothing of it was run", result.stderr)
        for text in says:
            self.assertIn(text, result.stderr)
        self.assertEqual(self.forge_calls(), [], "the Forge was opened")
        self.assertNotIn("is about to be installed", result.stdout)

    def assertNothingUnpacked(self):
        self.assertFalse(self.release_dir.exists())
        leftovers = [path.name for path in self.release_dir.parent.glob(".release-*")] if self.release_dir.parent.exists() else []
        self.assertEqual(leftovers, [])


class Bootstrap(ReleaseTest):
    def test_installs_the_latest_stable_version_once_its_attestation_is_verified(self):
        archive = self.publish("1.2.0", latest=True)
        self.publish("1.3.0-rc.1")
        self.attest(archive, "1.2.0")
        result = self.bootstrap()
        self.assertEqual(result.returncode, 0, result.stderr)
        # The version is said before the Forge opens.
        self.assertIn("Nebula 1.2.0 is about to be installed", result.stdout)
        self.assertLess(result.stdout.index("is about to be installed"), result.stdout.index("forge opened"))
        self.assertLess(result.stdout.index("The attestation is verified"), result.stdout.index("is about to be installed"))
        self.assertEqual((self.release_dir / "VERSION").read_text(), "1.2.0\n")
        [forge] = self.forge_calls()
        self.assertEqual(forge["argv"], ["install"])
        self.assertEqual(pathlib.Path(forge["file"]), self.release_dir / "forge/bin/nebula-forge")
        self.assertIn(f"/repos/{REPOSITORY}/releases/latest", [request["path"] for request in self.github.requests])
        self.assertNotIn(f"/repos/{REPOSITORY}/releases/tags/v1.3.0-rc.1", [r["path"] for r in self.github.requests])

    def test_checks_the_repository_the_tag_and_the_workflow_without_an_identity_on_github(self):
        archive = self.publish("1.2.0", latest=True)
        self.attest(archive, "1.2.0")
        self.assertEqual(self.bootstrap().returncode, 0)
        [call] = self.gh_calls()
        argv = call["argv"]
        self.assertEqual(argv[:2], ["attestation", "verify"])
        self.assertEqual(pathlib.Path(argv[2]).name, "nebula-1.2.0.tar.gz")
        self.assertIn("--deny-self-hosted-runners", argv)
        flags = [a for a in argv if a != "--deny-self-hosted-runners"]
        options = dict(zip(flags[3::2], flags[4::2]))
        self.assertEqual(options["--repo"], REPOSITORY)
        self.assertEqual(options["--source-ref"], "refs/tags/v1.2.0")
        self.assertEqual(options["--signer-workflow"], f"{REPOSITORY}/.github/workflows/release.yml")
        self.assertEqual(pathlib.Path(options["--bundle"]).name, "nebula-1.2.0.tar.gz.sigstore.json")
        self.assertEqual(options["--format"], "json")
        # No token, and a home of its own, removed with the temporary folder.
        self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & set(call["env"]))
        self.assertFalse(pathlib.Path(call["home"]).exists())
        self.assertEqual([r["authorization"] for r in self.github.requests if r["authorization"]], [])
        self.assertEqual([p.name for p in self.root.glob("nebula-bootstrap-*")], [])

    def test_installs_a_pre_version_asked_for_by_its_number(self):
        self.publish("1.2.0", latest=True)
        archive = self.publish("1.3.0-rc.1")
        self.attest(archive, "1.3.0-rc.1")
        result = self.bootstrap("--release", "1.3.0-rc.1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pre-version 1.3.0-rc.1", result.stdout)
        self.assertEqual((self.release_dir / "VERSION").read_text(), "1.3.0-rc.1\n")
        self.assertNotIn(f"/repos/{REPOSITORY}/releases/latest", [r["path"] for r in self.github.requests])
        self.assertIn("--source-ref", self.gh_calls()[0]["argv"])
        self.assertIn("refs/tags/v1.3.0-rc.1", self.gh_calls()[0]["argv"])

    def test_never_takes_a_pre_version_as_the_latest(self):
        archive = self.publish("1.3.0-rc.1", latest=True)
        self.attest(archive, "1.3.0-rc.1")
        self.assertRefused(self.bootstrap(), "is a pre-version")
        self.assertEqual(self.gh_calls(), [])
        self.assertNothingUnpacked()

    def test_says_when_no_stable_version_is_published(self):
        self.publish("1.0.0-rc.1")
        self.assertRefused(self.bootstrap(), "no stable version published yet")

    def test_refuses_a_version_that_is_not_published(self):
        self.assertRefused(self.bootstrap("--release", "1.9.0"), "has no published version 1.9.0")

    def test_refuses_a_release_whose_tag_is_another(self):
        archive = self.publish("1.2.0", tag="v1.2.1")
        self.attest(archive, "1.2.0")
        self.assertRefused(self.bootstrap("--release", "1.2.0"), "gave the release v1.2.1")

    def test_refuses_an_archive_without_its_attestation(self):
        self.publish("1.2.0", latest=True, bundle=False)
        self.assertRefused(self.bootstrap(), "has no attestation")
        self.assertEqual(self.gh_calls(), [])
        self.assertNothingUnpacked()

    def test_refuses_an_archive_whose_attestation_gh_rejects(self):
        archive = self.publish("1.2.0", latest=True)
        self.attest(archive, "1.2.0", returncode=1,
                    stderr="Error: expected SourceRepositoryRef to be refs/tags/v1.2.0, got refs/heads/main\n")
        result = self.bootstrap()
        self.assertRefused(result, "does not prove it was built from LuckyFox31/Nebula-forge at the tag v1.2.0",
                           "got refs/heads/main")
        self.assertNothingUnpacked()

    def test_refuses_an_attestation_of_another_repository_tag_workflow_runner_or_file(self):
        cases = {
            "another repository": ({"sourceRepositoryURI": "https://github.com/someone/Nebula-forge"}, "comes from"),
            "another tag": ({"sourceRepositoryRef": "refs/tags/v1.1.0"}, "built from refs/tags/v1.1.0"),
            "a branch": ({"sourceRepositoryRef": "refs/heads/main"}, "built from refs/heads/main"),
            "another workflow": ({"buildSignerURI": f"https://github.com/{REPOSITORY}/.github/workflows/other.yml@refs/tags/v1.2.0"},
                                 "signed by"),
            "a self-hosted runner": ({"runnerEnvironment": "self-hosted"}, "not hosted by GitHub"),
        }
        archive = self.publish("1.2.0", latest=True)
        for case, (changes, says) in cases.items():
            with self.subTest(case):
                self.attest(archive, "1.2.0", **changes)
                self.assertRefused(self.bootstrap(), says)
                self.assertNothingUnpacked()
        with self.subTest("another file"):
            self.attest(archive, "1.2.0", digest="1" * 64)
            self.assertRefused(self.bootstrap(), "about another file")
            self.assertNothingUnpacked()

    def test_refuses_an_answer_of_gh_without_any_attestation(self):
        archive = self.publish("1.2.0", latest=True)
        (self.gh_dir / "answer.json").write_text(json.dumps({"returncode": 0, "stdout": "[]"}))
        self.assertRefused(self.bootstrap(), "no attestation matched")
        self.assertNothingUnpacked()
        del archive

    def test_refuses_an_archive_that_would_write_outside_of_its_folder(self):
        for name, members in {"a path out": [("nebula-1.2.0/../../evil", "x")],
                              "another top folder": [("elsewhere/file", "x")]}.items():
            with self.subTest(name):
                archive = self.publish("1.2.0", latest=True, extra=members)
                self.attest(archive, "1.2.0")
                self.assertRefused(self.bootstrap())
                self.assertNothingUnpacked()
                self.assertFalse((self.root / "evil").exists())

    def test_refuses_an_archive_that_says_another_version_or_lacks_the_forge(self):
        archive = self.publish("1.2.0", latest=True, files={"VERSION": "1.1.0\n"})
        self.attest(archive, "1.2.0")
        self.assertRefused(self.bootstrap(), "says it is the version 1.1.0")
        self.assertNothingUnpacked()

    def test_unpacks_root_owned_files_in_place_of_the_version_there(self):
        self.release_dir.mkdir(parents=True)
        (self.release_dir / "VERSION").write_text("1.1.0\n")
        (self.release_dir / "stale").write_text("from 1.1.0")
        archive = self.publish("1.2.0", latest=True, files={"roles/x/files/script": "#!/bin/sh\n"})
        self.attest(archive, "1.2.0")
        self.assertEqual(self.bootstrap().returncode, 0)
        self.assertEqual((self.release_dir / "VERSION").read_text(), "1.2.0\n")
        self.assertFalse((self.release_dir / "stale").exists())
        self.assertEqual(sorted(p.name for p in self.release_dir.parent.iterdir()), ["release"])
        # No write for the group or the others, whatever the archive says.
        for path in self.release_dir.rglob("*"):
            self.assertFalse(path.stat().st_mode & 0o022, path)

    def leave_installation(self, status, version="1.1.0"):
        """What a Forge left: its release unpacked, and its state with the entry of the installation."""
        self.release_dir.mkdir(parents=True)
        (self.release_dir / "VERSION").write_text(f"{version}\n")
        (self.release_dir / "forge/bin").mkdir(parents=True)
        (self.release_dir / "forge/bin/nebula-forge").write_text(FAKE_FORGE)
        state = pathlib.Path(self.env["NEBULA_FORGE_STATE"])
        state.parent.mkdir(parents=True)
        steps = {"preflight": {"status": "done"}, **({"install": {"status": status}} if status else {})}
        state.write_text(json.dumps({"forge_state": 1, "steps": steps}))

    def test_takes_up_an_installation_in_progress_with_its_release_before_anything_is_replaced(self):
        self.leave_installation("running")
        archive = self.publish("1.2.0", latest=True)
        self.attest(archive, "1.2.0")
        for arguments in ((), ("--release", "1.2.0")):
            with self.subTest(arguments=arguments):
                result = self.bootstrap(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("An installation of Nebula 1.1.0 is in progress on this server: nothing is downloaded, "
                              "the Forge takes it up where it stopped.", result.stdout)
                self.assertEqual((self.release_dir / "VERSION").read_text(), "1.1.0\n")
                self.assertEqual(self.forge_calls()[-1]["argv"], ["install"])
                self.assertEqual(self.github.requests, [])
        self.assertIn("The version 1.2.0 asked for is not installed", result.stdout)

    def test_refuses_a_server_where_nebula_is_installed_and_keeps_its_release(self):
        for status in ("done", None):
            with self.subTest(status=status):
                shutil.rmtree(self.root / "opt", ignore_errors=True)
                shutil.rmtree(self.root / "var", ignore_errors=True)
                self.leave_installation(status)
                config = pathlib.Path(self.env["NEBULA_FORGE_CONFIG"])
                if status is None:
                    config.parent.mkdir(parents=True, exist_ok=True)
                    config.write_text("{}")
                archive = self.publish("1.2.0", latest=True)
                self.attest(archive, "1.2.0")
                result = self.bootstrap()
                self.assertRefused(result, "Nebula is already installed on this server: sudo nebula update installs "
                                   "a new version")
                self.assertEqual((self.release_dir / "VERSION").read_text(), "1.1.0\n")
                self.assertEqual(self.github.requests, [])

    def test_downloads_the_release_of_an_installation_in_progress_that_lost_it(self):
        self.leave_installation("running")
        shutil.rmtree(self.release_dir)
        archive = self.publish("1.2.0", latest=True)
        self.attest(archive, "1.2.0")
        result = self.bootstrap()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.release_dir / "VERSION").read_text(), "1.2.0\n")
        self.assertEqual(self.forge_calls()[-1]["argv"], ["install"])

    def test_refuses_to_replace_a_release_whose_state_it_cannot_read(self):
        self.leave_installation("running")
        pathlib.Path(self.env["NEBULA_FORGE_STATE"]).write_text("{not json")
        result = self.bootstrap()
        self.assertRefused(result, "cannot read the state of the Forge", "nothing was replaced")
        self.assertEqual((self.release_dir / "VERSION").read_text(), "1.1.0\n")

    def test_needs_root(self):
        archive = self.publish("1.2.0", latest=True)
        self.attest(archive, "1.2.0")
        if os.geteuid() == 0:
            self.skipTest("the tests run as root")
        result = self.bootstrap(as_root=False)
        self.assertRefused(result, "needs root", "sudo")
        self.assertEqual(self.github.requests, [])

    def test_refuses_a_number_that_is_not_a_version(self):
        for text in ("latest", "1.2", "1.2.0-beta", "01.2.0", "1.2.0-rc.1; rm -rf /"):
            with self.subTest(text):
                result = self.bootstrap("--release", text)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("is not a version of Nebula", result.stderr)
        self.assertEqual(self.github.requests, [])


class PinnedGh(unittest.TestCase):
    """The gh of the check, when none is given: the pinned one, refused unless its SHA-256 is the one written."""

    def setUp(self):
        self.module = load("nebula_release", RELEASE)
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.github = FakeGitHub()
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        self.tarball = self.root / "gh.tar.gz"
        name = f"gh_{self.module.GH_VERSION}_linux_amd64"
        with tarfile.open(self.tarball, "w:gz") as tar:
            data = b"#!/bin/sh\necho gh\n"
            info = tarfile.TarInfo(f"{name}/bin/gh")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.github.routes[f"/v{self.module.GH_VERSION}/{name}.tar.gz"] = (200, self.tarball.read_bytes())

    def obtain(self, pinned):
        environment = {"NEBULA_FORGE_GH_DOWNLOAD": self.github.url}
        with mock.patch.dict(os.environ, environment), mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(self.module.platform, "machine", return_value="x86_64"), \
                mock.patch.dict(self.module.GH_SHA256, {"amd64": pinned}):
            os.environ.pop("NEBULA_FORGE_GH", None)
            return self.module.obtain_gh(self.root)

    def test_refuses_a_gh_that_is_not_the_pinned_one(self):
        with self.assertRaisesRegex(self.module.ReleaseError, "not the pinned one"):
            self.obtain("0" * 64)
        self.assertFalse((self.root / "gh").exists())

    def test_takes_the_pinned_gh_out_of_its_archive(self):
        gh = self.obtain(hashlib.sha256(self.tarball.read_bytes()).hexdigest())
        self.assertEqual(pathlib.Path(gh).read_text(), "#!/bin/sh\necho gh\n")
        self.assertEqual(pathlib.Path(gh).stat().st_mode & 0o777, 0o700)

    def test_pins_a_gh_that_verifies_a_bundle_without_a_login_for_each_machine(self):
        major, minor, _ = (int(part) for part in self.module.GH_VERSION.split("."))
        self.assertGreaterEqual((major, minor), (2, 49))
        self.assertEqual(set(self.module.GH_SHA256), {"amd64", "arm64"})
        for digest in self.module.GH_SHA256.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertTrue(self.module.GH_DOWNLOAD.startswith("https://github.com/cli/cli/"))

    def test_downloads_over_https_alone(self):
        for url in ("http://github.com/x", "ftp://example.com/x", "file:///etc/passwd"):
            with self.subTest(url), self.assertRaisesRegex(self.module.ReleaseError, "HTTPS only"):
                self.module.check_address(url)
        self.module.check_address("https://api.github.com/repos")


class ChooseUpdate(unittest.TestCase):
    """The rule of sudo nebula update and of its check (#254): which version is proposed to a server."""

    def setUp(self):
        self.module = load("nebula_release_choose", RELEASE)

    def releases(self, *versions, flagged=()):
        return [{"version": version, "prerelease": "-" in version or version in flagged, "notes": ""}
                for version in versions]

    def choose(self, installed, *versions, flagged=()):
        found = self.module.choose_update(installed, self.releases(*versions, flagged=flagged))
        return found and found["version"]

    def test_orders_the_pre_versions_before_their_version(self):
        ordered = ["1.2.0-rc.1", "1.2.0-rc.2", "1.2.0-rc.10", "1.2.0", "1.2.1", "1.10.0", "2.0.0-rc.1", "2.0.0"]
        self.assertEqual(sorted(reversed(ordered), key=self.module.version_key), ordered)

    def test_the_newest_of_the_major_and_never_a_pre_version_for_a_stable_server(self):
        self.assertEqual(self.choose("1.2.0", "1.2.0", "1.2.1", "1.5.0", "1.6.0-rc.1", "2.0.0"), "1.5.0")
        self.assertEqual(self.choose("1.2.0", "1.3.0", flagged=("1.3.0",)), None)
        self.assertEqual(self.choose("1.2.0", "1.1.0", "1.2.0"), None)

    def test_the_next_major_once_at_the_newest_of_its_own_never_two(self):
        self.assertEqual(self.choose("1.5.0", "1.5.0", "2.0.0", "2.1.0", "3.0.0"), "2.1.0")
        self.assertEqual(self.choose("1.5.0", "1.5.0", "2.0.0-rc.1"), None)

    def test_a_pre_version_server_follows_the_pre_versions_and_the_versions(self):
        self.assertEqual(self.choose("1.3.0-rc.1", "1.3.0-rc.2"), "1.3.0-rc.2")
        self.assertEqual(self.choose("1.3.0-rc.2", "1.3.0-rc.2", "1.3.0"), "1.3.0")

    def test_a_server_of_an_unknown_version_is_proposed_the_newest_stable(self):
        for installed in (None, "", "1.0.0-test"):
            with self.subTest(installed=installed):
                self.assertEqual(self.choose(installed, "1.2.0", "2.0.0", "2.1.0-rc.1"), "2.0.0")

    def test_text_from_github_cannot_drive_the_terminal(self):
        self.assertEqual(self.module.printable("a\x1b]52;c;evil\x07b\r\nc\td\x9b"), "a]52;c;evilb\nc\td")


class BuildRelease(unittest.TestCase):
    """The archive a tag publishes: git archive of the commit, without what stays with the maintainer."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.repository = self.root / "nebula-forge"
        files = {
            "VERSION": "1.2.0\n",
            "README.md": "Nebula\n",
            "playbooks/site.yml": "---\n",
            "playbooks/verify.yml": "---\n",
            "roles/base/tasks/main.yml": "---\n",
            "forge/bin/nebula-forge": "#!/usr/bin/env python3\n",
            "forge/nebula_forge/release.py": RELEASE.read_text(),
            "forge/nebula_forge/__init__.py": "",
            "forge/ansible.cfg": "[defaults]\n",
            "forge/inventory.yml": "---\n",
            "forge/requirements-ansible.txt": "",
            "requirements.yml": "---\n",
            "scripts/wizard-phone-pulsars.sh": "#!/bin/bash\n",
            "scripts/wizard-phone.sh": "#!/bin/bash\n",
            "scripts/find-secret-files.py": "#!/usr/bin/env python3\n",
            "scripts/build-release.py": "#!/usr/bin/env python3\n",
            "scripts/scan-tcp-ports.py": "#!/usr/bin/env python3\n",
            "tests/test_x.py": "",
            "docs/adr/0040.md": "# ADR\n",
            "prototypes/x/index.html": "",
            ".github/workflows/release.yml": "name: Release\n",
            "CLAUDE.md": "# Nebula\n",
            ".gitattributes": (ROOT / ".gitattributes").read_text(),
        }
        for name, text in files.items():
            path = self.repository / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.commit()

    def commit(self):
        identity = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull}
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "version"]):
            subprocess.run(["git", "-C", str(self.repository), *command], check=True, env=identity,
                           capture_output=True)

    def build(self, tag, **env):
        output = self.root / "dist"
        result = subprocess.run([sys.executable, str(BUILD), "--tag", tag, "--output", str(output),
                                 "--root", str(self.repository)], capture_output=True, text=True,
                                env={**os.environ, **env})
        return result, output

    def test_makes_the_archive_without_the_files_of_the_maintainer(self):
        result, output = self.build("v1.2.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        with tarfile.open(output / "nebula-1.2.0.tar.gz") as tar:
            names = {member.name for member in tar.getmembers() if member.isfile()}
        self.assertTrue(all(name.startswith("nebula-1.2.0/") for name in names), names)
        names = {name.removeprefix("nebula-1.2.0/") for name in names}
        self.assertEqual(names, {"VERSION", "README.md", "playbooks/site.yml", "roles/base/tasks/main.yml",
                                 "forge/bin/nebula-forge", "forge/nebula_forge/release.py",
                                 "forge/nebula_forge/__init__.py", "forge/ansible.cfg", "forge/inventory.yml",
                                 "forge/requirements-ansible.txt", "requirements.yml", "scripts/scan-tcp-ports.py"})
        self.assertEqual((output / "nebula-bootstrap.py").read_text(), RELEASE.read_text())

    def test_gives_the_workflow_what_it_publishes(self):
        outputs = self.root / "github-output"
        result, output = self.build("v1.2.0", GITHUB_OUTPUT=str(outputs))
        self.assertEqual(result.returncode, 0, result.stderr)
        written = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
        self.assertEqual(written, {"version": "1.2.0", "prerelease": "false",
                                   "archive": str(output / "nebula-1.2.0.tar.gz"),
                                   "bootstrap": str(output / "nebula-bootstrap.py")})

    def test_marks_a_pre_version(self):
        (self.repository / "VERSION").write_text("1.3.0-rc.2\n")
        self.commit()
        outputs = self.root / "github-output"
        result, _ = self.build("v1.3.0-rc.2", GITHUB_OUTPUT=str(outputs))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("prerelease=true", outputs.read_text().splitlines())

    def test_refuses_a_tag_that_is_not_that_of_version(self):
        for tag in ("v1.2.1", "1.2.0", "v1.2.0-rc.1"):
            with self.subTest(tag):
                result, output = self.build(tag)
                self.assertEqual(result.returncode, 1)
                self.assertIn("is not that of VERSION, v1.2.0", result.stderr)
                self.assertFalse((output / "nebula-1.2.0.tar.gz").exists())

    def test_a_major_version_says_what_it_asks_of_the_owner(self):
        (self.repository / "VERSION").write_text("2.0.0\n")
        self.commit()
        result, output = self.build("v2.0.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("2.0.0 is a major version: UPGRADING.md must say, under ## 2", result.stderr)
        (self.repository / "UPGRADING.md").write_text("# Updating\n\n## 2\n\n## 3\n\nLater.\n")
        self.commit()
        self.assertEqual(self.build("v2.0.0")[0].returncode, 1)
        (self.repository / "UPGRADING.md").write_text("# Updating\n\n## 2\n\nMove the backups first.\n")
        self.commit()
        result, output = self.build("v2.0.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        with tarfile.open(output / "nebula-2.0.0.tar.gz") as tar:
            self.assertIn("nebula-2.0.0/UPGRADING.md", tar.getnames())

    def test_refuses_a_version_that_is_not_one(self):
        (self.repository / "VERSION").write_text("1.2\n")
        self.commit()
        result, _ = self.build("v1.2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not 1.x.y", result.stderr)

    def test_refuses_an_archive_without_what_the_forge_applies(self):
        for needed in ("forge/ansible.cfg", "forge/inventory.yml", "forge/requirements-ansible.txt", "requirements.yml"):
            with self.subTest(needed=needed):
                (self.repository / needed).unlink()
                self.commit()
                result, _ = self.build("v1.2.0")
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"the archive would lack {needed}", result.stderr)
                (self.repository / needed).write_text("---\n")
                self.commit()

    def test_refuses_an_archive_that_would_hold_verify_yml(self):
        attributes = self.repository / ".gitattributes"
        attributes.write_text(attributes.read_text().replace("/playbooks/verify.yml export-ignore\n", ""))
        self.commit()
        result, _ = self.build("v1.2.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("playbooks/verify.yml", result.stderr)

    def test_refuses_an_archive_that_would_hold_a_recipe_of_the_maintainer(self):
        attributes = self.repository / ".gitattributes"
        attributes.write_text(attributes.read_text().replace("/scripts/wizard-phone.sh export-ignore\n", ""))
        self.commit()
        result, _ = self.build("v1.2.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("scripts/wizard-phone.sh", result.stderr)

    def test_the_repository_itself_leaves_the_files_of_the_maintainer_out(self):
        # A folder marked export-ignore is left out whole by git archive (see above), its files read unspecified.
        paths = ["playbooks/verify.yml", "playbooks/inventory/verify.yml", "ansible.cfg", "tests", "docs", "prototypes",
                 ".github", "scripts/wizard-phone-pulsars.sh", "scripts/wizard-phone.sh", "scripts/wizard-phone-lib.sh",
                 "scripts/find-secret-files.py", "scripts/build-release.py"]
        result = subprocess.run(["git", "-C", str(ROOT), "check-attr", "export-ignore", "--", *paths],
                                capture_output=True, text=True, check=True)
        for line in result.stdout.splitlines():
            self.assertTrue(line.endswith(": export-ignore: set"), line)
        result = subprocess.run(["git", "-C", str(ROOT), "check-attr", "export-ignore", "--", "playbooks/site.yml",
                                 "roles/nebula_cli/files/nebula", "VERSION", "forge/nebula_forge/release.py"],
                                capture_output=True, text=True, check=True)
        for line in result.stdout.splitlines():
            self.assertTrue(line.endswith(": export-ignore: unspecified"), line)


class Workflow(unittest.TestCase):
    """The workflow that publishes a tag, read as text (no YAML parser in the standard library)."""

    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_publishes_on_a_tag_with_the_permissions_of_an_attestation_and_no_more(self):
        self.assertRegex(self.text, r'(?m)^on:\n  push:\n    tags:\n      - "v\*"\n')
        self.assertIn("permissions: {}", self.text)
        for permission in ("contents: write", "id-token: write", "attestations: write"):
            self.assertIn(permission, self.text)
        self.assertNotIn("secrets.", self.text)

    def test_pins_each_action_by_its_commit(self):
        uses = re.findall(r"uses: (\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r"^[\w-]+/[\w-]+@[0-9a-f]{40}$")
        self.assertTrue(any(action.startswith("actions/attest@") for action in uses))

    def test_publishes_the_archive_its_bundle_and_the_bootstrap_a_pre_version_never_as_the_latest(self):
        self.assertIn("scripts/build-release.py --tag", self.text)
        self.assertIn('"$ARCHIVE.sigstore.json"', self.text)
        self.assertIn("--prerelease --latest=false", self.text)
        self.assertIn('"$BOOTSTRAP"', self.text)
        self.assertIn("--verify-tag", self.text)
        # The tag and the outputs reach the shell by the environment only, never pasted into a script.
        lines = self.text.splitlines()
        scripts = []
        for number, line in enumerate(lines):
            if line.strip().startswith("run:"):
                indent = len(line) - len(line.lstrip())
                block = [line.split("run:", 1)[1]]
                for following in lines[number + 1:]:
                    if following.strip() and len(following) - len(following.lstrip()) <= indent:
                        break
                    block.append(following)
                scripts.append("\n".join(block))
        self.assertEqual(len(scripts), 2)
        for script in scripts:
            self.assertNotIn("${{", script)

    def test_names_the_bundle_as_the_bootstrap_looks_for_it(self):
        module = load("nebula_release_names", RELEASE)
        self.assertEqual(module.bundle_name("1.2.0"), "nebula-1.2.0.tar.gz.sigstore.json")
        self.assertEqual(module.RELEASE_WORKFLOW, ".github/workflows/release.yml")
        self.assertTrue(WORKFLOW.exists())


class Version(unittest.TestCase):
    """One version for the CLI, the warden and the Observatory, read from /etc/nebula/version (ADR 0040)."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.file = self.root / "version"
        self.file.write_text("1.2.0\n")
        # No nebula.conf: a fresh server has none, and --version needs none.
        self.env = {**os.environ, "NEBULA_VERSION_FILE": str(self.file), "NEBULA_CONFIG": str(self.root / "none"),
                    "NEBULA_WARDEN_CONFIG": str(self.root / "none")}

    def run_tool(self, tool, **env):
        return subprocess.run([sys.executable, str(tool), "--version"], capture_output=True, text=True,
                              env={**self.env, **env}, timeout=30)

    def test_nebula_and_the_warden_print_the_installed_version(self):
        for tool, name in ((CLI, "nebula"), (WARDEN, "nebula-warden")):
            with self.subTest(name):
                result = self.run_tool(tool)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, f"{name} 1.2.0\n", ""))
                result = self.run_tool(tool, NEBULA_VERSION_FILE=str(self.root / "missing"))
                self.assertEqual((result.returncode, result.stdout), (0, f"{name} unknown\n"))

    def test_the_cli_the_warden_and_the_observatory_read_the_same_file(self):
        self.assertEqual(load("nebula_cli_version", CLI).VERSION_FILE, "/etc/nebula/version")
        self.assertEqual(load("nebula_warden_version", WARDEN).VERSION_FILE, "/etc/nebula/version")
        self.assertIn('export const VERSION_FILE = "/etc/nebula/version";', OBSERVATORY_VERSION.read_text())
        defaults = (ROOT / "roles/nebula_cli/defaults/main.yml").read_text()
        self.assertIn("nebula_cli_version_file: /etc/nebula/version", defaults)
        self.assertIn("playbook_dir ~ '/../VERSION'", defaults)

    def test_the_repository_has_a_version(self):
        version = (ROOT / "VERSION").read_text()
        self.assertTrue(version.endswith("\n") and version.count("\n") == 1)
        module = load("nebula_release_version", RELEASE)
        self.assertEqual(module.parse_version(version.strip()), version.strip())


if __name__ == "__main__":
    unittest.main()
