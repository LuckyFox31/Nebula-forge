"""Tests of the filters of the observatory role: the scrypt digest of the password, computed on the
Mac, and the list and digest of the sources sent to the server.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).parent.parent
PLUGIN = ROOT / "roles/observatory/filter_plugins/observatory.py"
spec = importlib.util.spec_from_file_location("observatory_filters", PLUGIN)
observatory_filters = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observatory_filters)
filters = observatory_filters.FilterModule().filters()
password_digest = filters["observatory_password_digest"]
sources = filters["observatory_sources"]
sources_digest = filters["observatory_sources_digest"]

# The same vector is checked by the server, in TypeScript (observatory/test/password.test.ts).
VECTOR = json.loads((ROOT / "observatory/test/password-vector.json").read_text())
PARAMS = {"n": 32768, "r": 8, "p": 1}


class PasswordDigestTest(unittest.TestCase):
    def test_the_digest_of_the_vector_is_kept(self):
        # The salt of the digest on the server is kept: a second run changes nothing.
        self.assertEqual(password_digest(VECTOR["password"], VECTOR["digest"], **PARAMS), VECTOR["digest"])

    def test_without_a_digest_a_new_one_is_made(self):
        digest = password_digest(VECTOR["password"], "", **PARAMS)
        self.assertRegex(digest, r"^scrypt\$32768\$8\$1\$[A-Za-z0-9_-]{22}\$[A-Za-z0-9_-]{43}$")
        self.assertEqual(password_digest(VECTOR["password"], digest, **PARAMS), digest)

    def test_a_new_digest_has_a_new_salt(self):
        self.assertNotEqual(password_digest(VECTOR["password"], "", **PARAMS), password_digest(VECTOR["password"], "", **PARAMS))

    def test_the_salt_of_the_vector_gives_the_digest_of_the_vector(self):
        salt = VECTOR["digest"].split("$")[4]
        self.assertEqual(observatory_filters.scrypt_digest(VECTOR["password"], salt, **PARAMS), VECTOR["digest"])

    def test_a_new_password_replaces_the_digest(self):
        digest = password_digest("another long password", VECTOR["digest"], **PARAMS)
        self.assertNotEqual(digest, VECTOR["digest"])
        self.assertEqual(password_digest("another long password", digest, **PARAMS), digest)

    def test_new_parameters_replace_the_digest(self):
        digest = password_digest(VECTOR["password"], VECTOR["digest"], n=16384, r=8, p=1)
        self.assertTrue(digest.startswith("scrypt$16384$8$1$"))

    def test_an_unreadable_digest_is_replaced(self):
        for existing in ("garbage", "scrypt$1$2", "scrypt$x$8$1$abc$def", "$$$$$"):
            with self.subTest(existing=existing):
                self.assertRegex(password_digest(VECTOR["password"], existing, **PARAMS), r"^scrypt\$32768\$")

    def test_the_digest_does_not_hold_the_password(self):
        self.assertNotIn(VECTOR["password"], password_digest(VECTOR["password"], "", **PARAMS))


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.directory.name)
        for path in ("package.json", "package-lock.json", "src/main.ts", "src/pages/Login.vue", "node_modules/vue/index.js", "dist/server.mjs", "test/api.test.ts"):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(path)

    def tearDown(self):
        self.directory.cleanup()

    def test_the_excluded_folders_are_left_out_at_the_top_only(self):
        (self.root / "src/test").mkdir()
        (self.root / "src/test/kept.ts").write_text("kept")
        self.assertEqual(
            sources(str(self.root), ["node_modules", "dist", "test"]),
            ["package-lock.json", "package.json", "src/main.ts", "src/pages/Login.vue", "src/test/kept.ts"],
        )

    def test_a_folder_without_the_lockfile_is_refused(self):
        # Rather than an empty list, which would remove every source on the server.
        (self.root / "package-lock.json").unlink()
        with self.assertRaisesRegex(ValueError, "package-lock.json"):
            sources(str(self.root), [])

    def test_the_files_of_finder_are_left_out(self):
        (self.root / "src/.DS_Store").write_bytes(b"\0")
        self.assertNotIn("src/.DS_Store", sources(str(self.root), []))

    def test_the_digest_changes_with_a_content(self):
        files = sources(str(self.root), ["node_modules"])
        before = sources_digest(str(self.root), files)
        self.assertEqual(sources_digest(str(self.root), files), before)
        (self.root / "src/main.ts").write_text("changed")
        self.assertNotEqual(sources_digest(str(self.root), files), before)

    def test_the_digest_changes_with_a_name(self):
        before = sources_digest(str(self.root), ["package.json", "src/main.ts"])
        (self.root / "src/main.ts").rename(self.root / "src/index.ts")
        self.assertNotEqual(sources_digest(str(self.root), ["package.json", "src/index.ts"]), before)


if __name__ == "__main__":
    unittest.main()
