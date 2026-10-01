"""Tests of the dev server of First Light (roles/first_light/files/first-light/dev-server.py).

The server runs as a command, in a copy of First Light in a temporary folder, on a free port.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

FIRST_LIGHT = pathlib.Path(__file__).parent.parent / "roles/first_light/files/first-light"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class DevServerTest(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        shutil.copytree(FIRST_LIGHT, self.folder, dirs_exist_ok=True)
        self.site = self.folder / "site"
        self.port = free_port()
        self.server = subprocess.Popen(
            [sys.executable, self.folder / "dev-server.py"],
            cwd=self.folder,
            env={**os.environ, "PORT": str(self.port), "LIVE_RELOAD_TIMEOUT": "2"},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.server.wait)
        self.addCleanup(self.server.terminate)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.1).close()
                break
            except OSError:
                time.sleep(0.1)

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as response:
            return response.status, response.headers, response.read().decode()

    def version(self):
        return json.loads(self.get("/__live-reload")[2])["version"]

    def test_serves_the_page_of_first_light_with_the_live_reload_script(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("First Light", body)
        self.assertIn("/__live-reload", body)
        self.assertLess(body.index("/__live-reload"), body.index("</body>"))
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_serves_the_other_files_of_the_site_as_they_are(self):
        (self.site / "data.txt").write_text("plain </body> text\n")
        status, _, body = self.get("/data.txt")
        self.assertEqual((status, body), (200, "plain </body> text\n"))

    def test_answers_404_outside_the_site(self):
        for path in ("/missing.html", "/../dev-server.py", "/%2e%2e/docker-compose.yml"):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    self.get(path)
                self.assertEqual(error.exception.code, 404)

    def test_answers_at_once_when_the_page_has_an_older_version(self):
        started = time.monotonic()
        answer = json.loads(self.get("/__live-reload?version=older")[2])
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(answer["version"], self.version())

    def test_answers_as_soon_as_a_file_of_the_site_changes(self):
        version = self.version()

        def change():
            time.sleep(0.5)
            (self.site / "index.html").write_text("<html><body>Changed</body></html>\n")

        threading.Thread(target=change).start()
        answer = json.loads(self.get(f"/__live-reload?version={version}")[2])
        self.assertNotEqual(answer["version"], version)
        self.assertIn("Changed", self.get("/")[2])

    def test_sees_a_new_and_a_removed_file(self):
        version = self.version()
        (self.site / "new.css").write_text("body {}\n")
        self.assertNotEqual(self.version(), version)
        version = self.version()
        (self.site / "new.css").unlink()
        self.assertNotEqual(self.version(), version)

    def test_answers_with_the_same_version_when_nothing_changes_for_a_while(self):
        # Proxies cut requests that wait too long: the page then asks again.
        version = self.version()
        started = time.monotonic()
        answer = json.loads(self.get(f"/__live-reload?version={version}")[2])
        self.assertGreaterEqual(time.monotonic() - started, 1.5)
        self.assertEqual(answer["version"], version)


if __name__ == "__main__":
    unittest.main()
