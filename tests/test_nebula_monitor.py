"""Tests of nebula-monitor (roles/monitoring/files/nebula-monitor), called as a command.

ntfy is replaced by a local HTTP server that records what it receives. The disk alert is driven by
its threshold: 0 % is always exceeded, 100 % never is.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import http.server
import os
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
    """Records each notification; answers 500 when the server is told to fail."""

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.server.received.append({"path": self.path, "headers": dict(self.headers), "body": body})
        self.send_response(500 if self.server.failing else 200)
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

    def configure(self, threshold, repeat_hours=24):
        self.config = self.folder / "monitoring.conf"
        self.config.write_text(textwrap.dedent(f"""\
            [monitoring]
            ntfy_url = http://127.0.0.1:{self.ntfy.server_port}/{TOPIC}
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
        self.assertIn("ntfy", result.stderr)
        self.assertNotIn(TOPIC, result.stderr)
        self.ntfy.failing = False
        self.assertEqual(self.monitor("disk").returncode, 0)
        self.assertEqual(len(self.ntfy.received), 2)

    def test_the_health_ping_is_quiet_and_gives_the_disk_usage(self):
        result = self.monitor("ping")
        self.assertEqual(result.returncode, 0, result.stderr)
        [ping] = self.ntfy.received
        self.assertEqual(ping["headers"]["Priority"], "low")
        self.assertRegex(ping["body"], rf"^Nebula is up\. Disk {self.folder}: \d+ % full\.$")

    def test_messages_never_hold_the_topic(self):
        self.configure(threshold=0)
        self.monitor("disk")
        self.monitor("ping")
        for notification in self.ntfy.received:
            self.assertNotIn(TOPIC, notification["body"])
            self.assertNotIn(TOPIC, str(notification["headers"]))

    def test_an_unreadable_configuration_is_explained(self):
        self.config = self.folder / "missing.conf"
        result = self.monitor("ping")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
