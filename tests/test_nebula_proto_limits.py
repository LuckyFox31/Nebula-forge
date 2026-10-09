"""Tests of nebula-proto-limits (roles/resources/files/nebula-proto-limits), called as a command.

The units of systemd are a temporary folder, the control groups another, and systemctl a fake one at the head of the
PATH, which records its arguments.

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

LIMITS = pathlib.Path(__file__).parent.parent / "roles/resources/files/nebula-proto-limits"
GIB = 2**30
DROPIN = "60-nebula-limit.conf"


class ProtoLimitsTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.units = self.root / "system"
        # The default ceiling of every Proto, as Ansible writes it.
        (self.units / "nebula-protos-.slice.d").mkdir(parents=True)
        (self.units / "nebula-protos-.slice.d" / "50-nebula-default.conf").write_text("[Slice]\nMemoryMax=50%\n")
        self.cgroups = self.root / "cgroup"
        (self.cgroups / "nebula.slice" / "nebula-protos.slice").mkdir(parents=True)
        self.limits = self.root / "limits.json"
        meminfo = self.root / "meminfo"
        meminfo.write_text("MemTotal:        8388608 kB\n")
        self.calls = self.root / "calls"
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "systemctl").write_text(f'#!/bin/sh\necho "$*" >> {self.calls}\nexit ${{FAKE_SYSTEMCTL_STATUS:-0}}\n')
        (bin_dir / "systemctl").chmod(0o755)
        config = self.root / "proto-limits.conf"
        config.write_text(textwrap.dedent(f"""\
            [limits]
            limits_file = {self.limits}
            slices_parent = nebula-protos
            units_dir = {self.units}
            cgroup_root = {self.cgroups}
            meminfo_file = {meminfo}
            default_memory = 50%
            """))
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                    "NEBULA_PROTO_LIMITS_CONFIG": str(config)}

    def apply(self, memory=None, text=None, **env):
        if text is not None:
            self.limits.write_text(text)
        elif memory is not None:
            self.limits.write_text(json.dumps({"memory": memory}))
        return subprocess.run([sys.executable, LIMITS], capture_output=True, text=True, env={**self.env, **env})

    def systemctl_calls(self):
        calls = self.calls.read_text().splitlines() if self.calls.exists() else []
        self.calls.unlink(missing_ok=True)
        return calls

    def dropins(self):
        return {path.parent.name: path.read_text() for path in self.units.glob(f"*.d/{DROPIN}")}

    def running(self, proto_slice):
        (self.cgroups / "nebula.slice" / "nebula-protos.slice" / proto_slice).mkdir()

    def test_writes_a_dropin_per_proto_with_its_own_ceiling_and_applies_it_to_the_running_slices(self):
        self.running("nebula-protos-shop.slice")
        result = self.apply({"shop": 4 * GIB, "my-blog": 2 * GIB})
        self.assertEqual(result.returncode, 0, result.stderr)
        dropins = self.dropins()
        self.assertEqual(sorted(dropins), ["nebula-protos-my_blog.slice.d", "nebula-protos-shop.slice.d"])
        self.assertIn(f"[Slice]\nMemoryMax={4 * GIB}\n", dropins["nebula-protos-shop.slice.d"])
        self.assertTrue(dropins["nebula-protos-shop.slice.d"].startswith("# Managed by nebula-proto-limits"))
        # The slice of my-blog does not run: it reads its drop-in when it starts.
        self.assertEqual(self.systemctl_calls(),
                         ["daemon-reload", f"set-property --runtime nebula-protos-shop.slice MemoryMax={4 * GIB}"])

    def test_changes_nothing_a_second_time(self):
        self.running("nebula-protos-shop.slice")
        self.apply({"shop": 4 * GIB})
        self.systemctl_calls()
        before = self.dropins()
        result = self.apply({"shop": 4 * GIB})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.dropins(), before)
        self.assertEqual(self.systemctl_calls(), [])

    def test_gives_the_default_ceiling_back_to_a_proto_without_its_own(self):
        self.running("nebula-protos-shop.slice")
        self.apply({"shop": 4 * GIB, "blog": 2 * GIB})
        self.systemctl_calls()
        result = self.apply({"blog": 2 * GIB})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.dropins()), ["nebula-protos-blog.slice.d"])
        self.assertFalse((self.units / "nebula-protos-shop.slice.d").exists())
        self.assertTrue((self.units / "nebula-protos-.slice.d" / "50-nebula-default.conf").exists())
        self.assertEqual(self.systemctl_calls(),
                         ["daemon-reload", "set-property --runtime nebula-protos-shop.slice MemoryMax=50%"])
        # A file gone: every Proto has the default ceiling.
        self.limits.unlink()
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.dropins(), {})

    def test_leaves_out_what_is_not_a_proto_nor_a_ceiling_within_the_memory_of_the_server(self):
        result = self.apply({"shop": 4 * GIB, "../etc": GIB, "Blog": GIB, "tiny": 1024, "huge": 64 * GIB,
                             "text": "4G", "yes": True})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.dropins()), ["nebula-protos-shop.slice.d"])
        for name in ("'../etc'", "'Blog'", "tiny", "huge", "text", "yes"):
            self.assertIn(name, result.stderr)

    def test_changes_nothing_from_a_file_it_cannot_read(self):
        self.apply({"shop": 4 * GIB})
        self.systemctl_calls()
        for text in ("{", "[]", '{"memory": []}'):
            with self.subTest(text=text):
                result = self.apply(text=text)
                self.assertEqual(result.returncode, 0)
                self.assertIn("nothing changes", result.stderr)
                self.assertEqual(sorted(self.dropins()), ["nebula-protos-shop.slice.d"])
                self.assertEqual(self.systemctl_calls(), [])

    def test_fails_when_systemd_refuses(self):
        result = self.apply({"shop": 4 * GIB}, FAKE_SYSTEMCTL_STATUS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("systemctl daemon-reload failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
