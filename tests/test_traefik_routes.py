"""The routes of Traefik a container of a Proto may carry are checked twice, by scripts that stay on their own (ADR
0031): nebula, whose guard reads the compose file before it launches it, and nebula-warden, which reads each container
created through the socket of a Proto. These tests check that both let through the labels nebula proto expose writes,
and refuse the same others."""

import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).parent.parent
DOMAIN = "example.com"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


CLI = load("nebula_cli_routes", "roles/nebula_cli/files/nebula")
WARDEN = load("nebula_warden_routes", "roles/warden/files/nebula-warden")


class TraefikRoutesTest(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        protos = pathlib.Path(temporary.name)
        (protos / "shop").mkdir()
        (protos / "blog").mkdir()
        (protos / "blog" / CLI.OVERRIDE_FILE).write_text(CLI.render_override(
            "blog", {"api": CLI.Preview("blog-api", 8000, True)}, {"domain": DOMAIN}))
        self.config = {"protos_dir": protos, "domain": DOMAIN, "enclosure_container": "nebula-enclosure-{proto}",
                       "code_server_container": "nebula-code-{proto}", "slices_parent": "nebula-protos"}

    def verdicts(self, labels):
        cli = CLI.traefik_refusal(labels, "shop", self.config)
        warden = WARDEN.Scope("shop", self.config).route_refusal(labels)
        return cli, warden

    def test_both_hold_the_same_constants(self):
        self.assertEqual(CLI.RESERVED_NAMES, WARDEN.RESERVED_NAMES)
        self.assertEqual(CLI.TRAEFIK_PREFIX, WARDEN.TRAEFIK_PREFIX)
        self.assertEqual(CLI.OVERRIDE_FILE, WARDEN.OVERRIDE_FILE)
        self.assertEqual(CLI.PROTO_NETWORK, WARDEN.PROTO_NETWORK)

    def test_both_let_through_the_labels_nebula_proto_expose_writes(self):
        override = CLI.render_override("shop", {"web": CLI.Preview("shop", 3000, True),
                                                "api": CLI.Preview("shop-api", 8000, False)}, self.config)
        for service, subdomain, port in (("web", "shop", 3000), ("api", "shop-api", 8000)):
            labels = CLI.preview_labels("shop", subdomain, port, DOMAIN)
            with self.subTest(service=service):
                for label in labels.items():
                    self.assertIn('"' + "=".join(label) + '"', override)
                self.assertEqual(WARDEN.Scope("shop", self.config).preview_labels(subdomain, port), labels)
                self.assertEqual(self.verdicts(labels), (None, None))
        self.assertEqual(self.verdicts({}), (None, None))
        self.assertEqual(self.verdicts({"org.acme.team": "web"}), (None, None))

    def test_both_refuse_the_same_others(self):
        preview = CLI.preview_labels("shop", "shop", 80, DOMAIN)
        for case, labels in {
            "the Observatory": {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"},
            "a middleware": {**preview, "traefik.http.routers.shop.middlewares": "strip@docker"},
            "a reserved subdomain": CLI.preview_labels("shop", "nebula", 80, DOMAIN),
            "the name of another Proto": CLI.preview_labels("shop", "blog", 80, DOMAIN),
            "a Preview of another Proto": CLI.preview_labels("shop", "blog-api", 80, DOMAIN),
            "the network of another Proto": CLI.preview_labels("blog", "shop", 80, DOMAIN),
            "a key in capitals": {**preview, "TRAEFIK.http.routers.shop.entrypoints": "websecure"},
        }.items():
            with self.subTest(case=case):
                cli, warden = self.verdicts(labels)
                self.assertIsNotNone(cli)
                self.assertEqual(cli, warden)


if __name__ == "__main__":
    unittest.main()
