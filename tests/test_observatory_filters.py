"""Tests of the filters of the observatory role: the list and the digest of the sources it builds the Observatory from.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).parent.parent
PLUGIN = ROOT / "roles/observatory/filter_plugins/observatory.py"
spec = importlib.util.spec_from_file_location("observatory_filters", PLUGIN)
observatory_filters = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observatory_filters)
filters = observatory_filters.FilterModule().filters()
sources = filters["observatory_sources"]
sources_digest = filters["observatory_sources_digest"]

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
