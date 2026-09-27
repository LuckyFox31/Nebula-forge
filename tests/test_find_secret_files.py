"""Tests of scripts/find-secret-files.py, which looks for the administrator token on the server.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import hashlib
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parent.parent / "scripts/find-secret-files.py"
SECRET = "Ab3_dE-f" * 5  # 40 characters, like a Cloudflare API token


def find(*directories, secret=SECRET):
    digest = hashlib.sha256(secret.encode()).hexdigest()
    result = subprocess.run(
        [sys.executable, SCRIPT, digest, str(len(secret)), *map(str, directories)],
        capture_output=True, text=True, check=True,
    )
    return sorted(result.stdout.splitlines())


class FindSecretFilesTest(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())

    def write(self, name, content):
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return str(path)

    def test_finds_the_secret_after_an_equal_sign(self):
        path = self.write("etc/env", f"TUNNEL_TOKEN=abc\nCLOUDFLARE_API_TOKEN={SECRET}\n")
        self.assertEqual(find(self.directory), [path])

    def test_finds_the_secret_in_json_and_in_subdirectories(self):
        path = self.write("containers/1/config.v2.json", f'{{"Env":["TOKEN={SECRET}"]}}')
        self.assertEqual(find(self.directory), [path])

    def test_finds_the_secret_in_a_binary_file(self):
        path = self.write("data.bin", b"\x00\xff" + SECRET.encode() + b"\x00")
        self.assertEqual(find(self.directory), [path])

    def test_ignores_files_without_the_secret(self):
        self.write("other", "A" * 40 + "\n" + SECRET[:-1] + "\n")
        self.assertEqual(find(self.directory), [])

    def test_ignores_the_secret_inside_a_longer_run(self):
        # Not this token: another, longer value that happens to contain it.
        self.write("longer", "x" + SECRET + "\n")
        self.assertEqual(find(self.directory), [])

    def test_searches_every_directory_given(self):
        first = self.write("a/env", SECRET)
        second = self.write("b/env", SECRET)
        self.assertEqual(find(self.directory / "a", self.directory / "b"), sorted([first, second]))

    def test_a_missing_directory_is_not_an_error(self):
        self.assertEqual(find(self.directory / "missing"), [])


if __name__ == "__main__":
    unittest.main()
