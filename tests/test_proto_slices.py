"""The slice of a Proto is named in three scripts that stay on their own (ADR 0032): nebula, which launches the
enclosures and reads the memory of the slices, nebula-warden, which puts the containers into them, and
nebula-proto-limits, root, which gives them their ceilings. These tests check that the three agree."""

import importlib.machinery
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).parent.parent


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


CLI = load("nebula_cli_script", "roles/nebula_cli/files/nebula")
WARDEN = load("nebula_warden_script", "roles/warden/files/nebula-warden")
LIMITS = load("nebula_proto_limits_script", "roles/resources/files/nebula-proto-limits")

PROTOS = ["a", "shop", "my-shop", "a-b-c", "first-light", "x1", "9lives", "nursery", "a" * 63, "b-" * 31 + "c"]


class ProtoSlicesTest(unittest.TestCase):

    def config(self, parent="nebula-protos"):
        return {"slices_parent": parent, "cgroup_root": pathlib.Path("/sys/fs/cgroup")}

    def test_the_three_scripts_hold_the_same_constants(self):
        self.assertEqual(CLI.SLICES_PARENT, WARDEN.SLICES_PARENT)
        self.assertEqual(CLI.OOM_SCORE_ADJ, WARDEN.OOM_SCORE_ADJ)
        self.assertEqual(CLI.MIN_PROTO_MEMORY, LIMITS.MIN_MEMORY)
        self.assertEqual(CLI.NAME_PATTERN.pattern, WARDEN.NAME_PATTERN.pattern)
        self.assertEqual(CLI.NAME_PATTERN.pattern, LIMITS.NAME_PATTERN.pattern)

    def test_the_three_scripts_name_the_slice_of_a_proto_alike(self):
        for parent in ("nebula-protos", "protos"):
            config = self.config(parent)
            for proto in PROTOS:
                with self.subTest(parent=parent, proto=proto):
                    self.assertTrue(CLI.NAME_PATTERN.fullmatch(proto))
                    expected = CLI.proto_slice(proto, config)
                    self.assertEqual(WARDEN.proto_slice(proto, config), expected)
                    self.assertEqual(LIMITS.proto_slice(proto, config), expected)
                    self.assertNotIn("-", expected[len(parent) + 1:])

    def test_the_cli_and_the_warden_give_a_pulse_and_a_role_the_slice_of_their_proto(self):
        config = self.config()
        for proto in PROTOS:
            for name in (f"{proto}.nightly", f"{proto}.a-b", f"{proto}+code-server"):
                with self.subTest(name=name):
                    self.assertEqual(CLI.proto_slice(name, config), LIMITS.proto_slice(proto, config))
                    self.assertEqual(WARDEN.proto_slice(name, config), LIMITS.proto_slice(proto, config))

    def test_the_cli_reads_the_control_group_the_limits_write(self):
        config = self.config()
        for proto in PROTOS:
            with self.subTest(proto=proto):
                self.assertEqual(CLI.slice_folder(proto, config),
                                 LIMITS.cgroup_folder(LIMITS.proto_slice(proto, config), config))
        self.assertEqual(CLI.slice_folder("my-shop", config),
                         pathlib.Path("/sys/fs/cgroup/nebula.slice/nebula-protos.slice/nebula-protos-my_shop.slice"))


if __name__ == "__main__":
    unittest.main()
