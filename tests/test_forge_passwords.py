"""Tests of the digests of the passwords the Forge computes on the server (forge/nebula_forge/passwords.py): the ones
the Observatory and code-server check, which the roles take from the configuration (ADR 0010, 0017, 0038).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "forge"))

from nebula_forge import passwords  # noqa: E402

# The vector the server of the Observatory checks too (observatory/test/password.test.ts).
VECTOR = json.loads((ROOT / "observatory/test/password-vector.json").read_text())


class ObservatoryDigestTest(unittest.TestCase):
    def test_gives_the_digest_of_the_vector(self):
        salt = VECTOR["digest"].split("$")[4]
        decoded = base64.urlsafe_b64decode(salt + "=" * (-len(salt) % 4))
        self.assertEqual(passwords.observatory_digest(VECTOR["password"], decoded), VECTOR["digest"])

    def test_has_the_format_the_observatory_checks(self):
        digest = passwords.observatory_digest("a long password of the test")
        self.assertRegex(digest, r"^scrypt\$32768\$8\$1\$[A-Za-z0-9_-]{22}\$[A-Za-z0-9_-]{43}$")

    def test_salts_each_digest(self):
        self.assertNotEqual(passwords.observatory_digest("a long password"), passwords.observatory_digest("a long password"))


class CodeServerDigestTest(unittest.TestCase):
    def test_is_the_sha256_code_server_checks(self):
        self.assertEqual(passwords.code_server_digest("a long password"), hashlib.sha256(b"a long password").hexdigest())


if __name__ == "__main__":
    unittest.main()
