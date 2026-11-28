"""Tests of the digests of the passwords the Forge computes on the server (forge/nebula_forge/passwords.py): the ones
the Observatory and code-server check, the ones the roles take from the configuration (ADR 0010, 0017, 0038).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import hashlib
import importlib.util
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "forge"))

from nebula_forge import passwords  # noqa: E402

spec = importlib.util.spec_from_file_location("observatory_filters", ROOT / "roles/observatory/filter_plugins/observatory.py")
observatory_filters = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observatory_filters)
# The vector the server of the Observatory checks too (observatory/test/password.test.ts).
VECTOR = json.loads((ROOT / "observatory/test/password-vector.json").read_text())


def role_default(role, name):
    text = (ROOT / f"roles/{role}/defaults/main.yml").read_text()
    return int(re.search(rf"^{name}: (\d+)$", text, re.MULTILINE).group(1))


class ObservatoryDigestTest(unittest.TestCase):
    def test_uses_the_parameters_of_the_observatory_role(self):
        for name, value in (("n", passwords.SCRYPT_N), ("r", passwords.SCRYPT_R), ("p", passwords.SCRYPT_P)):
            self.assertEqual(role_default("observatory", f"observatory_scrypt_{name}"), value, name)

    def test_gives_the_digest_of_the_vector(self):
        salt = VECTOR["digest"].split("$")[4]
        decoded = base64.urlsafe_b64decode(salt + "=" * (-len(salt) % 4))
        self.assertEqual(passwords.observatory_digest(VECTOR["password"], decoded), VECTOR["digest"])

    def test_is_a_digest_the_role_keeps_for_this_password(self):
        digest = passwords.observatory_digest("a long password of the test")
        kept = observatory_filters.observatory_password_digest("a long password of the test", digest, 32768, 8, 1)
        self.assertEqual(kept, digest)
        self.assertRegex(digest, r"^scrypt\$32768\$8\$1\$[A-Za-z0-9_-]{22}\$[A-Za-z0-9_-]{43}$")

    def test_salts_each_digest(self):
        self.assertNotEqual(passwords.observatory_digest("a long password"), passwords.observatory_digest("a long password"))


class CodeServerDigestTest(unittest.TestCase):
    def test_is_the_sha256_code_server_checks(self):
        self.assertEqual(passwords.code_server_digest("a long password"), hashlib.sha256(b"a long password").hexdigest())


if __name__ == "__main__":
    unittest.main()
