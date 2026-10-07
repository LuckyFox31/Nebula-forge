"""Tests of nebula-tools-update (roles/platform_tools/files/nebula-tools-update), called as a command.

The release server of Claude Code and the npm registry are replaced by a local HTTP server that serves
fake releases and records what it is asked. npm is a fake executable at the head of the PATH: it
writes a fake Playwright whose command records how it was called.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import hashlib
import http.server
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest

UPDATE = pathlib.Path(__file__).parent.parent / "roles/platform_tools/files/nebula-tools-update"
PLATFORM = "linux-x64"


def claude_binary(version):
    """A fake Claude Code: a script that tells its version, like the real one."""
    return f"#!/bin/sh\necho '{version} (Claude Code)'\n".encode()


class FakeReleases(http.server.BaseHTTPRequestHandler):
    """Serves the releases of Claude Code (latest, manifest.json, the binary) and the npm registry."""

    def do_GET(self):
        self.server.requested.append(self.path)
        server = self.server
        if self.path == "/claude/latest":
            body = server.latest.encode()
        elif self.path.startswith("/claude/") and self.path.endswith("/manifest.json"):
            version = self.path.split("/")[2]
            checksum = server.checksums.get(version, hashlib.sha256(claude_binary(version)).hexdigest())
            body = json.dumps({"version": version, "platforms": {
                PLATFORM: {"binary": "claude", "checksum": checksum, "size": len(claude_binary(version))},
            }}).encode()
        elif self.path.startswith("/claude/") and self.path.endswith(f"/{PLATFORM}/claude"):
            body = claude_binary(self.path.split("/")[2])
        elif self.path == "/npm/playwright/latest":
            body = json.dumps({"name": "playwright", "version": server.playwright}).encode()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


# npm install --prefix PREFIX ... playwright@VERSION: writes a Playwright whose command appends how it
# was called (its arguments and PLAYWRIGHT_BROWSERS_PATH) to the calls file, then fails when told to.
FAKE_NPM = textwrap.dedent("""\
    #!/bin/sh
    echo "npm $*" >> "$NEBULA_TEST_CALLS"
    prefix=""
    package=""
    while [ $# -gt 0 ]; do
      case "$1" in
        --prefix) prefix="$2"; shift ;;
        playwright@*) package="$1" ;;
      esac
      shift
    done
    version="${package#playwright@}"
    mkdir -p "$prefix/node_modules/playwright" "$prefix/node_modules/.bin"
    echo "{\\"name\\": \\"playwright\\", \\"version\\": \\"$version\\"}" > "$prefix/node_modules/playwright/package.json"
    cat > "$prefix/node_modules/.bin/playwright" <<'EOF'
    #!/bin/sh
    echo "playwright $* PLAYWRIGHT_BROWSERS_PATH=$PLAYWRIGHT_BROWSERS_PATH" >> "$NEBULA_TEST_CALLS"
    [ -z "$NEBULA_TEST_BROWSERS_FAIL" ] || { echo "download failed" >&2; exit 1; }
    revision="${NEBULA_TEST_REVISION:-1243}"
    mkdir -p "$PLAYWRIGHT_BROWSERS_PATH/chromium-$revision/chrome-linux64"
    touch "$PLAYWRIGHT_BROWSERS_PATH/chromium-$revision/chrome-linux64/chrome"
    mkdir -p "$PLAYWRIGHT_BROWSERS_PATH/chromium_headless_shell-$revision/chrome-headless-shell-linux64"
    EOF
    chmod +x "$prefix/node_modules/.bin/playwright"
    """)


class NebulaToolsUpdateTest(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.releases = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeReleases)
        self.releases.requested, self.releases.checksums = [], {}
        self.releases.latest, self.releases.playwright = "2.1.290", "1.63.0"
        threading.Thread(target=self.releases.serve_forever, daemon=True).start()
        self.addCleanup(self.releases.server_close)
        self.addCleanup(self.releases.shutdown)

        self.bin = self.folder / "bin"
        self.bin.mkdir()
        npm = self.bin / "npm"
        npm.write_text(FAKE_NPM)
        npm.chmod(0o755)
        self.calls = self.folder / "calls"
        self.calls.touch()

        self.claude_dir = self.folder / "tools/claude"
        self.playwright_dir = self.folder / "tools/playwright"
        address = f"http://127.0.0.1:{self.releases.server_port}"
        self.config = self.folder / "tools.conf"
        self.config.write_text(textwrap.dedent(f"""\
            [tools]
            claude_dir = {self.claude_dir}
            claude_releases = {address}/claude
            claude_channel = latest
            claude_platform = {PLATFORM}
            playwright_dir = {self.playwright_dir}
            playwright_registry = {address}/npm
            playwright_browsers = chromium
            npm = {self.bin / "npm"}
            """))

    def update(self, **environment):
        return subprocess.run(
            [sys.executable, UPDATE], capture_output=True, text=True,
            env={**os.environ, "NEBULA_TOOLS_CONFIG": str(self.config), "NEBULA_TEST_CALLS": str(self.calls),
                 **environment},
        )

    def claude_version(self):
        """What the claude of the platform says, run through its stable path."""
        return subprocess.run([self.claude_dir / "claude", "--version"], capture_output=True, text=True,
                              check=True).stdout.strip()

    def versions(self):
        return sorted(path.name for path in (self.claude_dir / "versions").iterdir())

    def calls_made(self):
        return self.calls.read_text().splitlines()

    # --- Claude Code ------------------------------------------------------------

    def test_installs_the_latest_claude_code_behind_a_stable_path(self):
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.claude_version(), "2.1.290 (Claude Code)")
        self.assertIn("Claude Code 2.1.290 installed", result.stdout)
        # Relative: the folder may be mounted elsewhere and still lead to its binary.
        self.assertEqual(os.readlink(self.claude_dir / "claude"), "versions/2.1.290")
        mode = (self.claude_dir / "versions/2.1.290").stat().st_mode
        self.assertEqual(stat.S_IMODE(mode), 0o755)

    def test_a_second_run_downloads_nothing(self):
        self.update()
        self.releases.requested.clear()
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Claude Code 2.1.290 is up to date", result.stdout)
        self.assertEqual([path for path in self.releases.requested if path.startswith("/claude/")],
                         ["/claude/latest"])

    def test_a_new_version_takes_the_stable_path_and_keeps_the_previous_one_only(self):
        for version in ("2.1.290", "2.1.291", "2.1.292"):
            self.releases.latest = version
            result = self.update()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.claude_version(), "2.1.292 (Claude Code)")
        # A session started before the update still runs the previous one.
        self.assertEqual(self.versions(), ["2.1.291", "2.1.292"])

    def test_refuses_a_binary_whose_checksum_differs_from_the_manifest(self):
        self.update()
        self.releases.latest = "2.1.291"
        self.releases.checksums["2.1.291"] = "0" * 64
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Claude Code 2.1.291: its checksum differs from the manifest", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.claude_version(), "2.1.290 (Claude Code)")
        self.assertEqual(self.versions(), ["2.1.290"])

    def test_refuses_a_latest_version_that_is_no_version(self):
        self.releases.latest = "<html>Service unavailable</html>"
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no version of Claude Code", result.stderr)
        self.assertFalse((self.claude_dir / "claude").exists())

    def test_a_platform_missing_from_the_manifest_is_explained(self):
        self.config.write_text(self.config.read_text().replace(PLATFORM, "linux-riscv"))
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("linux-riscv", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # --- Playwright -------------------------------------------------------------

    def test_installs_the_browsers_of_the_latest_playwright_in_the_platform_folder(self):
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Playwright 1.63.0 and its browsers installed", result.stdout)
        package = self.playwright_dir / "package"
        self.assertEqual(os.readlink(package), "packages/1.63.0")
        self.assertEqual(json.loads((package / "node_modules/playwright/package.json").read_text())["version"],
                         "1.63.0")
        [npm, playwright] = self.calls_made()
        self.assertIn("install", npm.split())
        self.assertIn("--ignore-scripts", npm.split())
        self.assertIn("playwright@1.63.0", npm.split())
        self.assertEqual(playwright,
                         f"playwright install chromium PLAYWRIGHT_BROWSERS_PATH={self.playwright_dir / 'browsers'}")
        self.assertTrue((self.playwright_dir / "browsers/chromium-1243").is_dir())

    # Playwright MCP brings its own Playwright, whose browsers may differ: it takes Chromium by this path.
    def test_a_stable_path_leads_to_the_chromium_of_the_platform(self):
        self.update()
        self.assertEqual(os.readlink(self.playwright_dir / "chromium"), "browsers/chromium-1243/chrome-linux64/chrome")
        self.releases.playwright = "1.64.0"
        result = self.update(NEBULA_TEST_REVISION="1250")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.readlink(self.playwright_dir / "chromium"), "browsers/chromium-1250/chrome-linux64/chrome")

    # A platform installed before the stable path existed gets it at the next run, without an update.
    def test_an_up_to_date_playwright_gets_the_stable_path_of_chromium(self):
        self.update()
        (self.playwright_dir / "chromium").unlink()
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.readlink(self.playwright_dir / "chromium"), "browsers/chromium-1243/chrome-linux64/chrome")

    def test_an_up_to_date_playwright_is_left_alone(self):
        self.update()
        self.calls.write_text("")
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Playwright 1.63.0 is up to date", result.stdout)
        self.assertEqual(self.calls_made(), [])

    def test_a_new_playwright_keeps_the_previous_package_only(self):
        for version in ("1.63.0", "1.64.0", "1.65.0"):
            self.releases.playwright = version
            self.assertEqual(self.update().returncode, 0)
        self.assertEqual(os.readlink(self.playwright_dir / "package"), "packages/1.65.0")
        self.assertEqual(sorted(path.name for path in (self.playwright_dir / "packages").iterdir()),
                         ["1.64.0", "1.65.0"])

    # A release withdrawn by its publisher: latest goes back to the version kept as the previous one.
    def test_both_go_back_to_the_previous_version_when_latest_does(self):
        for claude, playwright in (("2.1.290", "1.63.0"), ("2.1.291", "1.64.0"), ("2.1.290", "1.63.0")):
            self.releases.latest, self.releases.playwright = claude, playwright
            result = self.update()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.claude_version(), "2.1.290 (Claude Code)")
        self.assertEqual(os.readlink(self.playwright_dir / "package"), "packages/1.63.0")
        self.assertEqual(self.versions(), ["2.1.290", "2.1.291"])

    def test_browsers_that_fail_to_install_leave_the_previous_playwright(self):
        self.update()
        self.releases.playwright = "1.64.0"
        result = self.update(NEBULA_TEST_BROWSERS_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Playwright 1.64.0: the browsers did not install: download failed", result.stderr)
        self.assertEqual(os.readlink(self.playwright_dir / "package"), "packages/1.63.0")
        self.assertEqual(sorted(path.name for path in (self.playwright_dir / "packages").iterdir()), ["1.63.0"])

    # --- Both ---------------------------------------------------------------------

    def test_a_failure_of_claude_code_still_updates_playwright(self):
        self.releases.latest = "not a version"
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Playwright 1.63.0 and its browsers installed", result.stdout)

    def test_an_unreadable_configuration_is_explained(self):
        self.config = self.folder / "missing.conf"
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
