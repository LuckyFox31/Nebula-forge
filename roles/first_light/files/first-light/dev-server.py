"""The dev server of First Light: serves the site/ folder, and reloads the page when a file changes.

Python standard library only. Each HTML page it serves asks /__live-reload whether the site changed
since it was served; the server answers as soon as a file of site/ is saved, or after a while
without change (proxies cut requests that wait too long), and the page then asks again.
"""

import functools
import hashlib
import http.server
import json
import os
import pathlib
import time
import urllib.parse

SITE = pathlib.Path(__file__).resolve().parent / "site"
PORT = int(os.environ.get("PORT", "8000"))
# How long a page waits for a change before asking again, in seconds.
TIMEOUT = float(os.environ.get("LIVE_RELOAD_TIMEOUT", "25"))

LIVE_RELOAD_SCRIPT = """<script>
(async () => {
  const version = %s;
  // When the login to Cloudflare Access expires, its redirection makes every request fail: after a
  // few failures in a row, reloading the page goes through the login again.
  for (let failures = 0; failures < 3;) {
    try {
      const response = await fetch("/__live-reload?version=" + encodeURIComponent(version), {cache: "no-store"});
      if ((await response.json()).version !== version) return location.reload();
      failures = 0;
    } catch (error) {
      failures += 1;
      await new Promise((resume) => setTimeout(resume, 2000));
    }
  }
  location.reload();
})();
</script>
"""


def site_version():
    """Changes whenever a file of the site is saved, added or removed."""
    digest = hashlib.sha256()
    for path in sorted(SITE.rglob("*")):
        if path.is_file():
            status = path.stat()
            digest.update(f"{path.relative_to(SITE)}\0{status.st_mtime_ns}\0{status.st_size}\n".encode())
    return digest.hexdigest()[:16]


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/__live-reload":
            return self.live_reload(urllib.parse.parse_qs(url.query).get("version", [""])[0])
        path = pathlib.Path(self.translate_path(url.path))
        if path.is_dir():
            path = path / "index.html"
        if path.suffix == ".html" and path.is_file():
            return self.send_page(path)
        return super().do_GET()

    def send_page(self, path):
        page = path.read_text()
        script = LIVE_RELOAD_SCRIPT % json.dumps(site_version())
        end = page.rfind("</body>")
        page = page[:end] + script + page[end:] if end >= 0 else page + script
        self.send_body(page.encode(), "text/html; charset=utf-8")

    def live_reload(self, version):
        deadline = time.monotonic() + TIMEOUT
        current = site_version()
        while current == version and time.monotonic() < deadline:
            time.sleep(0.2)
            current = site_version()
        self.send_body(json.dumps({"version": current}).encode(), "application/json")

    def send_body(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    # On all the interfaces of the container: Traefik reaches it on the network of Traefik.
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), functools.partial(Handler, directory=SITE))
    print(f"First Light serves {SITE} on port {PORT}, and reloads the page when a file changes", flush=True)
    server.serve_forever()
