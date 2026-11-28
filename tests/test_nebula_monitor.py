"""Tests of nebula-monitor (roles/monitoring/files/nebula-monitor), called as a command.

ntfy is replaced by a local HTTP server that records what it receives. The disk alert is driven by
its threshold: 0 % is always exceeded, 100 % never is.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import http.server
import os
import socket
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest

MONITOR = pathlib.Path(__file__).parent.parent / "roles/monitoring/files/nebula-monitor"
TOPIC = "Xy7_kQ2-pL9mN4vR8tW1zA3bC5dE6fG0"


class FakeNtfy(http.server.BaseHTTPRequestHandler):
    """Records each notification; answers like ntfy.sh over its quota when told to fail."""

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.server.received.append({"path": self.path, "headers": dict(self.headers), "body": body})
        if self.server.failing:
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"code":42908,"http":429,"error":"limit reached: daily message quota reached"}')
        else:
            self.send_response(200)
            self.end_headers()

    def log_message(self, *arguments):
        pass


class NebulaMonitorTest(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.ntfy = http.server.HTTPServer(("127.0.0.1", 0), FakeNtfy)
        self.ntfy.received, self.ntfy.failing = [], False
        threading.Thread(target=self.ntfy.serve_forever, daemon=True).start()
        self.addCleanup(self.ntfy.server_close)
        self.addCleanup(self.ntfy.shutdown)
        self.configure(threshold=80)

    def configure(self, threshold, repeat_hours=24, host="127.0.0.1"):
        self.config = self.folder / "monitoring.conf"
        self.config.write_text(textwrap.dedent(f"""\
            [monitoring]
            ntfy_url = http://{host}:{self.ntfy.server_port}/{TOPIC}
            disk_paths = {self.folder}
            disk_threshold = {threshold}
            disk_repeat_hours = {repeat_hours}
            state_dir = {self.folder / "state"}
            """))

    def monitor(self, *arguments):
        return subprocess.run(
            [sys.executable, MONITOR, *arguments], capture_output=True, text=True,
            env={**os.environ, "NEBULA_MONITOR_CONFIG": str(self.config)},
        )

    def test_alerts_when_the_disk_exceeds_the_threshold(self):
        self.configure(threshold=0)
        result = self.monitor("disk")
        self.assertEqual(result.returncode, 0, result.stderr)
        [alert] = self.ntfy.received
        self.assertEqual(alert["path"], f"/{TOPIC}")
        self.assertEqual(alert["headers"]["Priority"], "high")
        self.assertRegex(alert["body"], rf"^Disk {self.folder} is \d+ % full \(alert above 0 %\)\.$")

    def test_stays_quiet_below_the_threshold(self):
        self.configure(threshold=100)
        result = self.monitor("disk")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.ntfy.received, [])

    def test_alerts_once_until_the_repeat_delay_has_passed(self):
        self.configure(threshold=0)
        self.monitor("disk")
        self.monitor("disk")
        self.assertEqual(len(self.ntfy.received), 1)
        self.configure(threshold=0, repeat_hours=0)
        self.monitor("disk")
        self.assertEqual(len(self.ntfy.received), 2)

    def test_alerts_again_after_the_disk_went_back_below_the_threshold(self):
        self.configure(threshold=0)
        self.monitor("disk")
        self.configure(threshold=100)
        self.monitor("disk")
        self.configure(threshold=0)
        self.monitor("disk")
        self.assertEqual(len(self.ntfy.received), 2)

    def test_a_threshold_given_on_the_command_line_always_alerts_and_leaves_no_trace(self):
        self.monitor("disk", "--threshold", "0")
        self.monitor("disk", "--threshold", "0")
        self.assertEqual(len(self.ntfy.received), 2)
        self.assertIn("alert above 0 %", self.ntfy.received[0]["body"])
        # The configured threshold still alerts the first time.
        self.configure(threshold=0)
        self.monitor("disk")
        self.assertEqual(len(self.ntfy.received), 3)

    def test_a_failed_alert_fails_and_is_sent_again_on_the_next_run(self):
        self.configure(threshold=0)
        self.ntfy.failing = True
        result = self.monitor("disk")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ntfy refused the notification: HTTP 429, limit reached: daily message quota reached", result.stderr)
        self.assertNotIn(TOPIC, result.stderr)
        self.ntfy.failing = False
        self.assertEqual(self.monitor("disk").returncode, 0)
        self.assertEqual(len(self.ntfy.received), 2)

    # ntfy.sh counts the quota of anonymous senders per /64 in IPv6, a block some hosting providers
    # share between their customers: IPv4 comes first, whatever the resolver prefers.
    def test_sends_over_ipv4_when_the_host_also_has_an_ipv6_address(self):
        if not socket.has_ipv6:
            self.skipTest("no IPv6 on this machine")

        class FakeNtfyOverIPv6(http.server.HTTPServer):
            address_family = socket.AF_INET6

        over_ipv6 = FakeNtfyOverIPv6(("::1", self.ntfy.server_port), FakeNtfy)
        over_ipv6.received, over_ipv6.failing = [], True
        threading.Thread(target=over_ipv6.serve_forever, daemon=True).start()
        self.addCleanup(over_ipv6.server_close)
        self.addCleanup(over_ipv6.shutdown)
        self.configure(threshold=0, host="localhost")
        result = self.monitor("disk")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.ntfy.received), 1)
        self.assertEqual(over_ipv6.received, [])

    def test_the_health_ping_is_quiet_and_gives_the_disk_usage(self):
        result = self.monitor("ping")
        self.assertEqual(result.returncode, 0, result.stderr)
        [ping] = self.ntfy.received
        self.assertEqual(ping["headers"]["Priority"], "low")
        self.assertRegex(ping["body"], rf"^Nebula is up\. Disk {self.folder}: \d+ % full\.$")

    # Started by systemd through OnFailure= (nebula-unit-failed@<unit>.service).
    def test_a_failed_unit_raises_an_alert_naming_it(self):
        result = self.monitor("failed", "nebula-backup")
        self.assertEqual(result.returncode, 0, result.stderr)
        [alert] = self.ntfy.received
        self.assertEqual(alert["headers"]["Priority"], "high")
        self.assertEqual(
            alert["body"], "nebula-backup failed. Read why on the server: journalctl -u nebula-backup",
        )

    # Started by dev through nebula-pulse-notify@<proto>.<pulsar>.<status>.service, at the end of a Pulse.
    def test_a_pulse_that_did_not_pass_raises_an_alert_naming_its_proto_and_pulsar(self):
        for status, words in (("failure", "failed"), ("timeout", "stopped at its maximum duration"),
                              ("quota", "stopped at the usage limit of Claude")):
            with self.subTest(status=status):
                self.ntfy.received.clear()
                result = self.monitor("pulse", f"shop.nightly.{status}")
                self.assertEqual(result.returncode, 0, result.stderr)
                [alert] = self.ntfy.received
                self.assertEqual(alert["headers"]["Priority"], "high")
                self.assertEqual(
                    alert["body"],
                    f"A Pulse of the Pulsar nightly of shop {words}. "
                    "Read its report with: nebula pulse list shop nightly",
                )

    def test_a_pulse_that_opened_a_pull_request_says_so_without_urgency(self):
        result = self.monitor("pulse", "my-shop.deps-2.pull-request")
        self.assertEqual(result.returncode, 0, result.stderr)
        [notice] = self.ntfy.received
        self.assertEqual(notice["headers"]["Priority"], "default")
        self.assertEqual(
            notice["body"],
            "A Pulse of the Pulsar deps-2 of my-shop opened or updated its draft pull request. "
            "Read its report with: nebula pulse list my-shop deps-2",
        )

    # dev starts the unit with any instance: nothing else than a Proto, a Pulsar and a known status
    # reaches the phone.
    def test_refuses_a_pulse_it_cannot_read(self):
        for instance in ("shop.nightly", "shop.nightly.success", "shop.nightly.skipped", "Shop.nightly.failure",
                         "shop.night.ly.failure", "shop.nightly.failure.x", "shop..failure",
                         "https://evil.example.failure", "shop.nightly.failure\nmore"):
            with self.subTest(instance=instance):
                result = self.monitor("pulse", instance)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("not a Pulse", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.ntfy.received, [])

    # Started by dev through nebula-guests-alert.service, when the sync of the Guests starts failing.
    def test_a_failed_sync_of_the_guests_raises_an_alert(self):
        result = self.monitor("guests")
        self.assertEqual(result.returncode, 0, result.stderr)
        [alert] = self.ntfy.received
        self.assertEqual(alert["headers"]["Priority"], "high")
        self.assertEqual(
            alert["body"],
            "The sync of the Guests with Cloudflare Access fails: a Guest may keep an access that ended. "
            "Read why in the Activity of the Observatory.",
        )

    def test_messages_never_hold_the_topic(self):
        self.configure(threshold=0)
        self.monitor("disk")
        self.monitor("ping")
        self.monitor("failed", "nebula-backup")
        self.monitor("pulse", "shop.nightly.failure")
        self.monitor("guests")
        for notification in self.ntfy.received:
            self.assertNotIn(TOPIC, notification["body"])
            self.assertNotIn(TOPIC, str(notification["headers"]))

    def test_alerts_not_set_up_send_nothing_and_never_fail(self):
        self.config.write_text(self.config.read_text().replace(
            f"ntfy_url = http://127.0.0.1:{self.ntfy.server_port}/{TOPIC}", "ntfy_url ="))
        for command in (["disk", "--threshold", "0"], ["ping"], ["failed", "nebula-backup"],
                        ["pulse", "shop.nightly.failure"], ["guests"]):
            with self.subTest(command):
                result = self.monitor(*command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("the alerts are not set up", result.stdout)
        self.assertEqual(self.ntfy.received, [])

    def test_an_unreadable_configuration_is_explained(self):
        self.config = self.folder / "missing.conf"
        result = self.monitor("ping")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
