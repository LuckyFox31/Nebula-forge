"""Tests of the warden (roles/warden/files/nebula-warden), through its sockets, as an enclosure sees them.

The warden runs as a command, with its settings in a temporary folder; the Docker of the server is a fake
daemon on a socket of its own, which answers like Docker just enough for docker compose and records what it
receives. The requests sent to the warden are those docker compose sends, their bodies included; when the
docker CLI and its compose plugin are installed, a few tests run docker compose itself against the warden.
The commands of an enclosure go to its socket of commands through the nebula of the enclosure itself
(roles/enclosure/files/nebula), and the warden runs them with a fake nebula CLI, which records its arguments.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import contextlib
import http.client
import http.server
import itertools
import json
import os
import pathlib
import shutil
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import urllib.parse

WARDEN = pathlib.Path(__file__).parent.parent / "roles/warden/files/nebula-warden"
CLIENT = pathlib.Path(__file__).parent.parent / "roles/enclosure/files/nebula"
API = "/v1.54"
PROJECT = "com.docker.compose.project"
SERVICE = "com.docker.compose.service"
DOMAIN = "example.com"


class FakeDocker(socketserver.ThreadingUnixStreamServer):
    """The Docker of the server: containers, networks, volumes, images and execs in memory, and the requests it
    received, as (method, path without the version, query, body, versioned). The warden relays a request with the
    version of the API it came with, and asks its own questions without one."""

    daemon_threads = True

    def __init__(self, path):
        self.requests = []
        self.containers = {}
        self.networks = {}
        self.volumes = {}
        self.images = {}
        self.execs = {}
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        super().__init__(str(path), FakeDockerHandler)

    def new_id(self):
        return f"{next(self.ids):064x}"

    def add_container(self, name, labels, running=True, **host):
        identifier = self.new_id()
        self.containers[identifier] = {
            "Id": identifier, "Name": f"/{name}", "Image": "busybox",
            "Config": {"Labels": labels, "Image": "busybox"}, "HostConfig": host,
            "State": {"Status": "running" if running else "created", "Running": running},
            "NetworkSettings": {"Networks": {}},
        }
        return identifier

    def add_network(self, name, labels):
        identifier = self.new_id()
        self.networks[identifier] = {"Id": identifier, "Name": name, "Driver": "bridge", "Labels": labels, "Containers": {}}
        return identifier

    def add_volume(self, name, labels):
        self.volumes[name] = {"Name": name, "Driver": "local", "Labels": labels, "Mountpoint": f"/var/lib/docker/volumes/{name}/_data"}

    def add_image(self, name, labels=None, pulled=True):
        """An image pulled under its name, with the digest of its registry; or built on the server, without one."""
        identifier = "sha256:" + self.new_id()
        tags = [name if ":" in name else f"{name}:latest"]
        repository = name.rpartition(":")[0] if ":" in name.rpartition("/")[2] else name
        digests = [f"{repository}@sha256:{identifier[-64:]}"] if pulled else []
        self.images[name] = {"Id": identifier, "RepoTags": tags, "RepoDigests": digests, "Config": {"Labels": labels or {}},
                             "Os": "linux", "Architecture": "arm64" if os.uname().machine in ("arm64", "aarch64") else "amd64",
                             "Created": "2026-01-01T00:00:00Z", "Size": 1000}
        return identifier

    def find(self, kind, ref):
        items = getattr(self, kind)
        for key, item in items.items():
            names = {key, item.get("Name"), str(item.get("Name", "")).lstrip("/"), *item.get("RepoTags", [])}
            if ref in names or (len(ref) >= 6 and key.startswith(ref)):
                return key, item
        return None, None

    def received(self, method=None, path=None):
        """The requests the warden relayed, with their version of the API."""
        return [request for request in self.requests
                if request[4] and (method is None or request[0] == method) and (path is None or request[1] == path)]


def multiplexed(data):
    """Data of the standard output, as Docker frames it on a stream without a terminal."""
    return b"\x01\x00\x00\x00" + len(data).to_bytes(4, "big") + data


def matches(labels, filters):
    for value in filters.get("label", {}):
        key, equal, expected = value.partition("=")
        if key not in labels or (equal and labels[key] != expected):
            return False
    return True


def parse_filters(query):
    raw = query.get("filters", [""])[-1]
    filters = json.loads(raw) if raw else {}
    return {key: dict.fromkeys(values, True) if isinstance(values, list) else values for key, values in filters.items()}


class FakeDockerHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *arguments):
        pass

    def address_string(self):
        return "docker"

    def read_body(self):
        if "chunked" in (self.headers.get("Transfer-Encoding") or ""):
            body = b""
            while True:
                size = int(self.rfile.readline().split(b";")[0], 16)
                if size == 0:
                    while self.rfile.readline() not in (b"\r\n", b""):
                        pass
                    return body
                body += self.rfile.read(size)
                self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def reply(self, status, data=None, headers=()):
        body = b"" if data is None else (data if isinstance(data, bytes) else json.dumps(data).encode())
        self.send_response(status)
        if data is not None and not isinstance(data, bytes):
            self.send_header("Content-Type", "application/json")
        for name, value in headers:
            self.send_header(name, value)
        if status not in (204, 304):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def missing(self, what, ref):
        self.reply(404, {"message": f"No such {what}: {ref}"})

    def stream(self, lines):
        """A chunked answer, a JSON object per chunk, as Docker streams the progress of a pull or a build."""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for line in lines:
            data = json.dumps(line).encode() + b"\r\n"
            self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
        self.wfile.write(b"0\r\n\r\n")

    def hijack(self, greeting, echo=True):
        """Upgrades the connection, as for attach, exec and the sessions of a build: says greeting, then echoes
        what it receives (or reads it, without echo) until the other side is done."""
        self.send_response(101)
        self.send_header("Content-Type", "application/vnd.docker.raw-stream")
        self.send_header("Connection", "Upgrade")
        self.send_header("Upgrade", "tcp")
        self.end_headers()
        self.wfile.write(greeting)
        self.wfile.flush()
        while data := self.rfile.read1(65536):
            if echo:
                self.wfile.write(data)
                self.wfile.flush()
        self.connection.shutdown(socket.SHUT_WR)
        self.close_connection = True

    def do_HEAD(self):
        self.handle_request()

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def do_PUT(self):
        self.handle_request()

    def do_DELETE(self):
        self.handle_request()

    def handle_request(self):
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        versioned = path.startswith("/v1.")
        if versioned:
            path = "/" + path.split("/", 2)[2]
        query = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        body = self.read_body() if self.command in ("POST", "PUT") else b""
        docker = self.server
        with docker.lock:
            docker.requests.append((self.command, path, query, json.loads(body) if body[:1] in (b"{", b"[") else body, versioned))
        parts = path.strip("/").split("/")
        try:
            self.dispatch(path, parts, query, body, docker)
        except BrokenPipeError:
            pass

    def dispatch(self, path, parts, query, body, docker):
        method = self.command
        info = {"Api-Version": "1.54", "Docker-Experimental": "false", "Ostype": "linux", "Builder-Version": "2"}
        if path == "/_ping":
            return self.reply(200, b"OK", headers=[("Content-Type", "text/plain"), *info.items()])
        if path == "/version":
            return self.reply(200, {"Version": "29.8.2", "ApiVersion": "1.54", "MinAPIVersion": "1.24", "Os": "linux", "Arch": "amd64"})
        if path == "/info":
            return self.reply(200, {"ID": "fake", "Name": "nebula", "ServerVersion": "29.8.2", "OSType": "linux",
                                    "Architecture": "x86_64", "SecurityOptions": [], "Swarm": {"LocalNodeState": "inactive"}})
        if path == "/events":
            filters = parse_filters(query)
            return self.stream([{"Type": "container", "Action": "start",
                                 "Actor": {"ID": key, "Attributes": item["Config"]["Labels"]}}
                                for key, item in docker.containers.items() if matches(item["Config"]["Labels"], filters)])
        if path == "/containers/json":
            filters = parse_filters(query)
            return self.reply(200, [{"Id": key, "Names": [item["Name"]], "Image": item["Image"], "Labels": item["Config"]["Labels"],
                                     "State": item["State"]["Status"], "Status": "Up", "Created": 0, "Ports": [], "Mounts": [],
                                     "NetworkSettings": item["NetworkSettings"]}
                                    for key, item in docker.containers.items() if matches(item["Config"]["Labels"], filters)])
        if path == "/containers/create":
            spec = json.loads(body)
            name = query.get("name", [""])[-1] or docker.new_id()[:12]
            identifier = docker.add_container(name, spec.get("Labels") or {}, running=False, **(spec.get("HostConfig") or {}))
            networks = (spec.get("NetworkingConfig") or {}).get("EndpointsConfig") or {}
            docker.containers[identifier]["NetworkSettings"]["Networks"] = {key: {"NetworkID": key} for key in networks}
            for network in networks:
                _, joined = docker.find("networks", network)
                if joined is not None:
                    joined["Containers"][identifier] = {"Name": name}
            return self.reply(201, {"Id": identifier, "Warnings": []})
        if parts[0] == "containers":
            key, item = docker.find("containers", urllib.parse.unquote(parts[1]))
            if item is None:
                return self.missing("container", parts[1])
            verb = parts[2] if len(parts) > 2 else ""
            if method == "DELETE":
                del docker.containers[key]
                for network in docker.networks.values():
                    network["Containers"].pop(key, None)
                return self.reply(204)
            if verb == "json":
                return self.reply(200, item)
            if verb in ("start", "restart", "unpause"):
                item["State"] = {"Status": "running", "Running": True}
                return self.reply(204)
            if verb in ("stop", "kill", "pause", "rename", "resize"):
                return self.reply(204 if verb != "resize" else 200)
            if verb == "wait":
                return self.reply(200, {"StatusCode": 0})
            if verb == "logs":
                return self.reply(200, multiplexed(b"hello\n"), headers=[("Content-Type", "application/vnd.docker.multiplexed-stream")])
            if verb == "attach":
                return self.hijack(multiplexed(b"attached\n"), echo=False)
            if verb == "exec":
                identifier = docker.new_id()
                docker.execs[identifier] = {"ID": identifier, "ContainerID": key, "Running": False, "ExitCode": 0}
                return self.reply(201, {"Id": identifier})
            if verb in ("top", "stats", "archive"):
                return self.reply(200, {})
        if parts[0] == "exec":
            key, item = docker.find("execs", parts[1])
            if item is None:
                return self.missing("exec instance", parts[1])
            if parts[2] == "start":
                return self.hijack(multiplexed(b"exec output\n"), echo=False)
            return self.reply(200, item)
        if path == "/images/json":
            return self.reply(200, [{"Id": item["Id"], "RepoTags": item["RepoTags"], "Labels": item["Config"]["Labels"]}
                                    for item in docker.images.values()])
        if path == "/images/create":
            name = query.get("fromImage", [""])[-1] + (":" + query["tag"][-1] if query.get("tag", [""])[-1] else "")
            docker.add_image(name)
            return self.stream([{"status": f"Pulling from {name}"}, {"status": "Download complete"}])
        if parts[0] == "images":
            name = urllib.parse.unquote("/".join(parts[1:-1] if method == "GET" else parts[1:]))
            key, item = docker.find("images", name)
            if item is None:
                return self.missing("image", name)
            if method == "DELETE":
                del docker.images[key]
                return self.reply(200, [{"Untagged": name}, {"Deleted": item["Id"]}])
            return self.reply(200, item if parts[-1] == "json" else [])
        if parts[0] == "distribution":
            return self.reply(200, {"Descriptor": {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": "sha256:" + "0" * 64, "size": 1},
                                    "Platforms": [{"architecture": "amd64", "os": "linux"}]})
        if path == "/build":
            return self.stream([{"stream": "Step 1/1 : FROM busybox\n"}, {"aux": {"ID": docker.add_image("built", pulled=False)}}])
        if path in ("/session", "/grpc"):
            return self.hijack(b"session\n")
        if path == "/networks":
            return self.reply(200, list(docker.networks.values()))
        if path == "/networks/create":
            spec = json.loads(body)
            identifier = docker.add_network(spec["Name"], spec.get("Labels") or {})
            return self.reply(201, {"Id": identifier, "Warning": ""})
        if parts[0] == "networks":
            key, item = docker.find("networks", urllib.parse.unquote(parts[1]))
            if item is None:
                return self.missing("network", parts[1])
            if method == "DELETE":
                if item["Containers"]:
                    return self.reply(403, {"message": f"error while removing network: network {item['Name']} has active endpoints"})
                del docker.networks[key]
                return self.reply(204)
            if len(parts) > 2:
                container_key, container = docker.find("containers", json.loads(body).get("Container") or "")
                if container is None:
                    return self.missing("container", json.loads(body).get("Container"))
                if parts[2] == "connect":
                    item["Containers"][container_key] = {"Name": container["Name"].lstrip("/")}
                    container["NetworkSettings"]["Networks"][item["Name"]] = {"NetworkID": key}
                else:
                    item["Containers"].pop(container_key, None)
                    container["NetworkSettings"]["Networks"].pop(item["Name"], None)
                return self.reply(200, b"")
            return self.reply(200, item)
        if path == "/volumes":
            filters = parse_filters(query)
            return self.reply(200, {"Volumes": [item for item in docker.volumes.values() if matches(item["Labels"], filters)], "Warnings": []})
        if path == "/volumes/create":
            spec = json.loads(body)
            docker.add_volume(spec["Name"], spec.get("Labels") or {})
            return self.reply(201, docker.volumes[spec["Name"]])
        if parts[0] == "volumes":
            item = docker.volumes.get(urllib.parse.unquote(parts[1]))
            if item is None:
                return self.missing("volume", parts[1])
            if method == "DELETE":
                del docker.volumes[parts[1]]
                return self.reply(204)
            return self.reply(200, item)
        self.reply(200, {"served": path})


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("docker", timeout=10)
        self.unix_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.unix_path))


class WardenTest(unittest.TestCase):
    """A warden over a fake Docker, with the Protos shop and blog, and the Activity of the Observatory."""

    PROTOS = ("shop", "blog")

    def setUp(self):
        # Short paths: a socket path is limited to 104 bytes on macOS, where /tmp is a symbolic link.
        self.root = pathlib.Path(os.path.realpath(tempfile.mkdtemp(prefix="w", dir="/tmp")))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.protos_dir = self.root / "protos"
        self.sockets_dir = self.root / "run"
        self.clones_dir = self.root / "clones"
        for proto in self.PROTOS:
            (self.protos_dir / proto).mkdir(parents=True)
        self.activity = self.root / "activity.db"
        db = sqlite3.connect(self.activity)
        db.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, "
                   "action TEXT NOT NULL, proto TEXT, service TEXT, result TEXT NOT NULL, error TEXT, origin TEXT, "
                   "reason TEXT)")
        db.commit()
        db.close()
        self.docker = FakeDocker(self.root / "docker.sock")
        threading.Thread(target=self.docker.serve_forever, daemon=True).start()
        self.addCleanup(self.docker.server_close)
        self.addCleanup(self.docker.shutdown)
        # The nebula CLI of the platform: records its arguments, one JSON array per line, and answers as
        # nebula-answer.json says, if there.
        self.cli_calls = self.root / "nebula-calls"
        self.cli_answer = self.root / "nebula-answer.json"
        fake_cli = self.root / "nebula"
        fake_cli.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import json, os, pathlib, sys, time
            with open({str(self.cli_calls)!r}, "a") as calls:
                calls.write(json.dumps(sys.argv[1:]) + "\\n")
            with open({str(self.cli_calls)!r} + ".compose", "a") as hosts:
                hosts.write(os.environ.get("NEBULA_COMPOSE_HOST", "") + "\\n")
            answer = pathlib.Path({str(self.cli_answer)!r})
            answer = json.loads(answer.read_text()) if answer.exists() else {{}}
            time.sleep(answer.get("sleep", 0))
            sys.stdout.write(answer.get("stdout", ""))
            sys.stderr.write(answer.get("stderr", ""))
            sys.exit(answer.get("status", 0))
        """))
        fake_cli.chmod(0o755)
        config = self.root / "warden.conf"
        config.write_text(textwrap.dedent(f"""\
            [warden]
            protos_dir = {self.protos_dir}
            domain = {DOMAIN}
            clones_dir = {self.clones_dir}
            sockets_dir = {self.sockets_dir}
            docker_socket = {self.root / "docker.sock"}
            activity_file = {self.activity}
            scan_interval = 0.1
            enclosure_container = nebula-enclosure-{{proto}}
            code_server_container = nebula-code-{{proto}}
            nebula_cli = {fake_cli}
            command_timeout = 3
            privileged_file = {self.root / "privileged.json"}
            links_file = {self.root / "links.json"}
            connections_file = {self.root / "connections.json"}
            platform_images = nebula-enclosure traefik cloudflare/cloudflared busybox
        """))
        self.warden_env = {**os.environ, "NEBULA_WARDEN_CONFIG": str(config)}
        self.warden = subprocess.Popen([sys.executable, str(WARDEN)], env=self.warden_env, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_warden)
        for proto in self.PROTOS:
            self.wait_for(lambda proto=proto: self.socket(proto).exists() and self.commands_socket(proto).exists(),
                          f"the sockets of {proto}")

    def stop_warden(self):
        self.warden.terminate()
        try:
            self.warden.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            self.warden.kill()
            self.warden.communicate()

    def wait_for(self, condition, what, timeout=10):
        deadline = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > deadline or self.warden.poll() is not None:
                self.fail(f"waited in vain for {what}")
            time.sleep(0.02)

    def socket(self, proto):
        return self.sockets_dir / proto / "docker.sock"

    def commands_socket(self, proto):
        return self.sockets_dir / proto / "commands.sock"

    def request(self, method, path, body=None, proto="shop", headers=None):
        """A request to the socket of a Proto: its status and its body, as JSON when it is."""
        connection = UnixConnection(self.socket(proto))
        try:
            data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
            connection.request(method, path, body=data, headers={"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            payload = response.read()
        finally:
            connection.close()
        try:
            return response.status, json.loads(payload)
        except ValueError:
            return response.status, payload

    def activity_entries(self):
        db = sqlite3.connect(self.activity)
        try:
            return db.execute("SELECT action, proto, service, origin, result, error FROM activity ORDER BY id").fetchall()
        finally:
            db.close()

    def forwarded(self, method, path):
        return self.docker.received(method, path)

    def make_privileged(self, *protos):
        """The Privileged Protos, as nebula writes them (ADR 0030)."""
        (self.root / "privileged.json").write_text(json.dumps({
            "privileged": {proto: {"since": "2026-10-01T00:00:00Z", "reason": None} for proto in protos},
            "requests": {},
        }))

    def reasons(self):
        db = sqlite3.connect(self.activity)
        try:
            return [row[0] for row in db.execute("SELECT reason FROM activity ORDER BY id")]
        finally:
            db.close()


def compose_container(proto, service, folder, **host):
    """The body of POST /containers/create as docker compose sends it for a service, with these settings of its HostConfig."""
    labels = {PROJECT: proto, SERVICE: service, "com.docker.compose.oneoff": "False",
              "com.docker.compose.container-number": "1", "com.docker.compose.version": "5.1.2",
              "com.docker.compose.project.working_dir": str(folder)}
    network = f"{proto}_default"
    return {
        "Image": "busybox:1.37", "Labels": labels, "AttachStdout": True, "AttachStderr": True, "Env": None, "Cmd": None,
        "HostConfig": {"Binds": [f"{folder}/data:/data:rw"], "NetworkMode": network, "PortBindings": {},
                       "RestartPolicy": {"Name": "", "MaximumRetryCount": 0}, "CgroupnsMode": "", "IpcMode": "",
                       "Cgroup": "", "PidMode": "", "Privileged": False, "UTSMode": "", "UsernsMode": "",
                       "CgroupParent": "", "ExtraHosts": [], "MaskedPaths": None, "ReadonlyPaths": None, **host},
        "NetworkingConfig": {"EndpointsConfig": {network: {"Aliases": [f"{proto}-{service}-1", service]}}},
    }


def compose_network(proto, key="default", **settings):
    return {"Name": f"{proto}_{key}", "Driver": "", "Scope": "", "IPAM": None, "Internal": False, "Attachable": False,
            "Ingress": False, "ConfigOnly": False, "ConfigFrom": None, "Options": None,
            "Labels": {PROJECT: proto, "com.docker.compose.network": key, "com.docker.compose.version": "5.1.2"}, **settings}


def compose_volume(proto, key="data", **settings):
    return {"Name": f"{proto}_{key}", "Labels": {PROJECT: proto, "com.docker.compose.volume": key,
                                                 "com.docker.compose.version": "5.1.2"}, **settings}


class ProtoObjects(WardenTest):
    """Docker holds the objects of shop and blog, a network of the platform, and the network of the Previews of shop."""

    def setUp(self):
        super().setUp()
        docker = self.docker
        self.shop_network = docker.add_network("shop_default", {PROJECT: "shop"})
        self.blog_network = docker.add_network("blog_default", {PROJECT: "blog"})
        self.proxy = docker.add_network("proxy", {})
        self.previews = docker.add_network("proto-shop", {"nebula.proto": "shop"})
        docker.add_network("proto-blog", {"nebula.proto": "blog"})
        docker.add_volume("shop_data", {PROJECT: "shop"})
        docker.add_volume("blog_data", {PROJECT: "blog"})
        docker.add_volume("loose", {})
        self.shop_web = docker.add_container("shop-web-1", {PROJECT: "shop", SERVICE: "web"})
        self.blog_web = docker.add_container("blog-web-1", {PROJECT: "blog", SERVICE: "web"})
        self.traefik = docker.add_container("traefik", {})
        docker.add_image("busybox:1.37")
        self.shop = self.protos_dir / "shop"

    def create(self, proto="shop", service="web", **host):
        folder = pathlib.Path(os.path.realpath(self.protos_dir / proto))
        return self.request("POST", f"{API}/containers/create?name={proto}-{service}-1",
                            compose_container(proto, service, folder, **host), proto=proto)

    def assertRelayed(self, method, path, status=None, body=None, proto="shop"):
        before = len(self.forwarded(method, path.split("?")[0]))
        answer = self.request(method, f"{API}{path}", body, proto=proto)
        self.assertEqual(len(self.forwarded(method, path.split("?")[0])), before + 1, f"{method} {path} must reach Docker: {answer}")
        if status is not None:
            self.assertEqual(answer[0], status, answer)
        return answer

    def assertRefused(self, method, path, body=None, proto="shop", says=()):
        before = list(self.docker.requests)
        status, answer = self.request(method, f"{API}{path}", body, proto=proto)
        self.assertEqual(status, 403, f"{method} {path} must be refused: {answer}")
        message = answer["message"]
        for text in says:
            self.assertIn(text, message)
        relayed = [request for request in self.docker.requests[len(before):] if request[4]]
        self.assertEqual(relayed, [], f"{method} {path} must not reach Docker")
        return message


class Endpoints(ProtoObjects):
    def test_relays_each_endpoint_docker_compose_and_the_usual_docker_commands_use(self):
        shop = self.shop_web
        exec_id = self.request("POST", f"{API}/containers/{shop}/exec", {"Cmd": ["true"], "Privileged": False})[1]["Id"]
        for method, path, status, body in (
            ("HEAD", "/_ping", 200, None),
            ("GET", "/_ping", 200, None),
            ("GET", "/version", 200, None),
            ("GET", "/info", 200, None),
            ("POST", "/auth", 200, {"username": "me", "password": "secret", "serveraddress": "ghcr.io"}),
            ("GET", "/events?since=0", 200, None),
            ("GET", "/containers/json?all=1", 200, None),
            ("GET", f"/containers/{shop}/json", 200, None),
            ("GET", f"/containers/{shop}/logs?stdout=1&stderr=1", 200, None),
            ("GET", f"/containers/{shop}/top", 200, None),
            ("GET", f"/containers/{shop}/stats?stream=0", 200, None),
            ("GET", f"/containers/{shop}/archive?path=/etc", 200, None),
            ("HEAD", f"/containers/{shop}/archive?path=/etc", 200, None),
            ("PUT", f"/containers/{shop}/archive?path=/tmp", 200, b"tar"),
            ("POST", f"/containers/{shop}/stop", 204, None),
            ("POST", f"/containers/{shop}/start", 204, None),
            ("POST", f"/containers/{shop}/restart", 204, None),
            ("POST", f"/containers/{shop}/kill", 204, None),
            ("POST", f"/containers/{shop}/pause", 204, None),
            ("POST", f"/containers/{shop}/unpause", 204, None),
            ("POST", f"/containers/{shop}/wait", 200, None),
            ("POST", f"/containers/{shop}/resize?h=24&w=80", 200, None),
            ("POST", f"/containers/{shop}/rename?name=shop-web-2", 204, None),
            ("GET", f"/exec/{exec_id}/json", 200, None),
            ("POST", f"/exec/{exec_id}/resize?h=24&w=80", None, None),
            ("GET", "/images/json", 200, None),
            ("POST", "/images/create?fromImage=ghcr.io/acme/api&tag=1.2", 200, None),
            ("GET", "/images/busybox:1.37/json", 200, None),
            ("GET", "/images/busybox:1.37/history", 200, None),
            ("GET", "/distribution/ghcr.io/acme/api:1.2/json", 200, None),
            ("POST", "/build?t=shop-web&networkmode=default", 200, b"context"),
            ("POST", "/build/cancel?id=1", 200, None),
            ("GET", "/networks", 200, None),
            ("GET", "/networks/shop_default", 200, None),
            ("GET", "/networks/proto-shop", 200, None),
            ("POST", "/networks/shop_default/connect", 200, {"Container": shop}),
            ("POST", "/networks/shop_default/disconnect", 200, {"Container": shop}),
            ("GET", "/volumes", 200, None),
            ("GET", "/volumes/shop_data", 200, None),
            ("POST", "/volumes/create", 201, compose_volume("shop", "cache")),
            ("DELETE", "/volumes/shop_cache", 204, None),
            ("POST", "/networks/create", 201, compose_network("shop", "back")),
            ("DELETE", "/networks/shop_back", 204, None),
            ("DELETE", f"/containers/{shop}?v=1&force=1", 204, None),
        ):
            with self.subTest(method=method, path=path):
                self.assertRelayed(method, path, status, body)
        self.assertEqual(self.activity_entries(), [])

    def test_relays_a_path_without_the_version_of_the_api(self):
        self.assertEqual(self.request("GET", "/containers/json")[0], 200)
        self.assertEqual(self.request("HEAD", "/_ping")[0], 200)

    def test_refuses_an_endpoint_out_of_its_list_without_reaching_docker(self):
        for method, path in (("GET", "/swarm"), ("POST", "/swarm/init"), ("GET", "/services"), ("GET", "/plugins"),
                             ("GET", "/system/df"), ("POST", "/containers/prune"), ("POST", "/volumes/prune"),
                             ("POST", "/networks/prune"), ("POST", "/images/prune"), ("POST", "/build/prune"),
                             ("POST", "/images/busybox:1.37/tag?repo=blog-web"), ("POST", "/images/busybox:1.37/push"),
                             ("GET", "/images/get?names=busybox"), ("POST", "/images/load"),
                             ("POST", f"/containers/{self.shop_web}/update"), ("POST", f"/commit?container={self.shop_web}"),
                             ("GET", f"/containers/{self.shop_web}/export"), ("GET", "/secrets")):
            with self.subTest(method=method, path=path):
                before = len(self.docker.requests)
                status, answer = self.request(method, f"{API}{path}", {} if method == "POST" else None)
                self.assertEqual(status, 403, answer)
                self.assertIn(f"the Docker of the Proto shop does not offer {method} {path.split('?')[0]}", answer["message"])
                self.assertEqual(self.docker.requests[before:], [])
        self.assertEqual(len(self.activity_entries()), 18)

    def test_keeps_the_connection_alive_across_requests(self):
        connection = UnixConnection(self.socket("shop"))
        self.addCleanup(connection.close)
        for path in ("/_ping", "/version", "/swarm", f"/containers/{self.shop_web}/json", "/containers/json"):
            connection.request("GET", f"{API}{path}")
            response = connection.getresponse()
            response.read()
            self.assertIn(response.status, (200, 403))
        self.assertEqual(len(self.docker.received("GET", "/containers/json")), 1)

    def test_streams_a_pull_and_relays_a_build_context_sent_in_chunks(self):
        status, answer = self.request("POST", f"{API}/images/create?fromImage=docker.io/library/node&tag=22")
        self.assertEqual(status, 200)
        self.assertIn(b"Download complete", answer if isinstance(answer, bytes) else json.dumps(answer).encode())
        connection = UnixConnection(self.socket("shop"))
        self.addCleanup(connection.close)
        context = [b"a" * 70000, b"b" * 10, b"c" * 5000]
        connection.request("POST", f"{API}/build?t=shop-web", body=iter(context), encode_chunked=True,
                           headers={"Content-Type": "application/x-tar"})
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn(b"FROM busybox", response.read())
        self.assertEqual(self.docker.received("POST", "/build")[-1][3], b"".join(context))

    def test_relays_a_hijacked_exec_both_ways(self):
        exec_id = self.request("POST", f"{API}/containers/{self.shop_web}/exec", {"Cmd": ["sh"], "AttachStdin": True})[1]["Id"]
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(str(self.socket("shop")))
            body = json.dumps({"Detach": False, "Tty": False}).encode()
            client.sendall(f"POST {API}/exec/{exec_id}/start HTTP/1.1\r\nHost: docker\r\nConnection: Upgrade\r\n"
                           f"Upgrade: tcp\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
            client.sendall(b"echo hi\n")
            client.shutdown(socket.SHUT_WR)
            received = b""
            while data := client.recv(65536):
                received += data
        self.assertTrue(received.startswith(b"HTTP/1.1 101"), received)
        self.assertIn(b"exec output\n", received)

    def test_relays_a_session_of_buildkit_both_ways(self):
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(str(self.socket("shop")))
            client.sendall(f"POST {API}/session HTTP/1.1\r\nHost: docker\r\nConnection: Upgrade\r\nUpgrade: h2c\r\n\r\n".encode())
            client.sendall(b"PRI * HTTP/2.0")
            client.shutdown(socket.SHUT_WR)
            received = b""
            while data := client.recv(65536):
                received += data
        self.assertTrue(received.startswith(b"HTTP/1.1 101"), received)
        self.assertTrue(received.endswith(b"session\nPRI * HTTP/2.0"), received)


class Sockets(WardenTest):
    def test_opens_a_socket_for_a_new_proto_and_closes_it_with_the_proto(self):
        (self.protos_dir / "notes").mkdir()
        self.wait_for(lambda: self.socket("notes").exists(), "the socket of notes")
        self.assertEqual(self.request("GET", f"{API}/containers/json", proto="notes")[0], 200)
        self.assertEqual(oct(self.socket("notes").stat().st_mode & 0o777), "0o666")
        shutil.rmtree(self.protos_dir / "notes")
        self.wait_for(lambda: not (self.sockets_dir / "notes").exists(), "the end of the socket of notes")

    def test_keeps_the_folder_of_a_socket_across_a_restart_for_the_enclosure_that_mounts_it(self):
        folder = self.sockets_dir / "shop"
        before = folder.stat().st_ino
        self.stop_warden()
        self.assertEqual(folder.stat().st_ino, before)
        self.warden = subprocess.Popen(self.warden.args, env=self.warden_env, stderr=subprocess.PIPE, text=True)
        self.wait_for(lambda: self.socket("shop").exists(), "the socket of shop again")
        self.assertEqual(folder.stat().st_ino, before)
        self.assertEqual(self.request("GET", f"{API}/_ping")[0], 200)

    def test_gives_no_socket_of_a_proto_to_the_nursery_nor_to_what_is_not_a_proto(self):
        (self.protos_dir / "nursery").mkdir()
        (self.protos_dir / "Not_A_Name").mkdir()
        (self.protos_dir / "CLAUDE.md").write_text("instructions")
        (self.protos_dir / "late").mkdir()
        # The warden opens the sockets of the Proto, then those of its code-server: both before the list is read.
        self.wait_for(lambda: self.socket("late").exists() and self.socket("late+code-server").exists(),
                      "the sockets of late and of its code-server")
        self.assertEqual(sorted(path.name for path in self.sockets_dir.iterdir()),
                         ["blog", "blog+code-server", "late", "late+code-server", "nursery", "shop", "shop+code-server"])
        # The Nursery has its socket of commands alone: no Docker, a folder of a Proto or not.
        self.assertEqual(sorted(path.name for path in (self.sockets_dir / "nursery").iterdir()), ["commands.sock"])

    def test_opens_the_socket_of_commands_of_the_nursery_without_a_folder_and_keeps_it(self):
        self.wait_for(lambda: self.commands_socket("nursery").exists(), "the socket of commands of the Nursery")
        self.assertEqual(oct(self.commands_socket("nursery").stat().st_mode & 0o777), "0o666")
        self.assertFalse(self.socket("nursery").exists())
        self.assertFalse((self.protos_dir / "nursery").exists())
        time.sleep(0.3)
        self.assertTrue(self.commands_socket("nursery").exists())

    def test_knows_the_proto_by_its_socket(self):
        self.docker.add_container("shop-web-1", {PROJECT: "shop", SERVICE: "web"})
        blog = self.docker.add_container("blog-web-1", {PROJECT: "blog", SERVICE: "web"})
        status, listed = self.request("GET", f"{API}/containers/json", proto="blog")
        self.assertEqual([container["Id"] for container in listed], [blog])
        status, answer = self.request("GET", f"{API}/containers/shop-web-1/json", proto="blog")
        self.assertEqual(status, 403)
        self.assertIn("not of the Proto blog", answer["message"])


class CodeServerSockets(ProtoObjects):
    """The sockets of the code-server of a Proto (ADR 0031): the Docker of its Proto, under a folder of its own."""

    def test_opens_the_sockets_of_the_code_server_of_each_proto_and_closes_them_with_the_proto(self):
        (self.protos_dir / "notes").mkdir()
        self.wait_for(lambda: self.socket("notes+code-server").exists() and self.commands_socket("notes+code-server").exists(),
                      "the sockets of the code-server of notes")
        self.assertEqual(oct(self.socket("notes+code-server").stat().st_mode & 0o777), "0o666")
        shutil.rmtree(self.protos_dir / "notes")
        self.wait_for(lambda: not (self.sockets_dir / "notes+code-server").exists(), "the end of the sockets of its code-server")

    def test_reaches_the_project_of_its_proto_alone(self):
        status, listed = self.request("GET", f"{API}/containers/json", proto="shop+code-server")
        self.assertEqual([container["Id"] for container in listed], [self.shop_web])
        self.assertRefused("GET", "/containers/blog-web-1/json", proto="shop+code-server", says=["is not of the Proto shop"])
        self.assertRefused("POST", f"/containers/{self.shop_web}/exec", {"Cmd": ["sh"], "Privileged": True},
                           proto="shop+code-server")

    def test_meets_the_creation_policy_of_its_proto(self):
        folder = pathlib.Path(os.path.realpath(self.shop))
        status, answer = self.request("POST", f"{API}/containers/create?name=shop-web-1",
                                      compose_container("shop", "web", folder, Privileged=True), proto="shop+code-server")
        self.assertEqual(status, 403, answer)
        self.assertEqual(self.activity_entries()[-1][:5], ("docker", "shop", "web", "docker", "failed"))


class Scope(ProtoObjects):
    def test_lists_the_containers_networks_and_volumes_of_the_project_only(self):
        status, containers = self.request("GET", f"{API}/containers/json?all=1")
        self.assertEqual([container["Id"] for container in containers], [self.shop_web])
        relayed = json.loads(self.docker.received("GET", "/containers/json")[-1][2]["filters"][-1])
        self.assertEqual(relayed, {"label": {f"{PROJECT}=shop": True}})
        status, networks = self.request("GET", f"{API}/networks")
        self.assertEqual(sorted(network["Name"] for network in networks), ["proto-shop", "shop_default"])
        status, volumes = self.request("GET", f"{API}/volumes")
        self.assertEqual([volume["Name"] for volume in volumes["Volumes"]], ["shop_data"])

    def test_keeps_the_filters_of_the_caller_and_never_widens_them_to_another_project(self):
        query = urllib.parse.quote(json.dumps({"label": [f"{PROJECT}=blog"], "status": ["running"]}))
        status, containers = self.request("GET", f"{API}/containers/json?filters={query}")
        self.assertEqual(containers, [])
        relayed = json.loads(self.docker.received("GET", "/containers/json")[-1][2]["filters"][-1])
        self.assertEqual(relayed, {"label": {f"{PROJECT}=blog": True, f"{PROJECT}=shop": True}, "status": {"running": True}})

    def test_filters_the_events_on_the_project(self):
        status, answer = self.request("GET", f"{API}/events?since=0")
        self.assertEqual(status, 200)
        self.assertIn(self.shop_web.encode(), answer if isinstance(answer, bytes) else json.dumps(answer).encode())
        self.assertNotIn(self.blog_web.encode(), answer if isinstance(answer, bytes) else json.dumps(answer).encode())
        relayed = json.loads(self.docker.received("GET", "/events")[-1][2]["filters"][-1])
        self.assertEqual(relayed, {"label": {f"{PROJECT}=shop": True}})

    def test_refuses_any_action_on_a_container_of_another_project(self):
        blog = self.blog_web
        for method, path in (("GET", f"/containers/{blog}/json"), ("GET", "/containers/blog-web-1/json"),
                             ("GET", f"/containers/{blog}/logs?stdout=1"), ("GET", f"/containers/{blog}/top"),
                             ("GET", f"/containers/{blog}/stats"), ("GET", f"/containers/{blog}/archive?path=/"),
                             ("PUT", f"/containers/{blog}/archive?path=/"), ("POST", f"/containers/{blog}/stop"),
                             ("POST", f"/containers/{blog}/start"), ("POST", f"/containers/{blog}/kill"),
                             ("POST", f"/containers/{blog}/attach?stream=1"), ("POST", f"/containers/{blog}/rename?name=x"),
                             ("DELETE", f"/containers/{blog}?force=1"), ("POST", f"/containers/{self.traefik}/stop")):
            with self.subTest(method=method, path=path):
                self.assertRefused(method, path, {} if method in ("POST", "PUT") else None,
                                   says=["is not of the Proto shop", "docker compose ps lists them"])

    def test_refuses_exec_in_a_container_of_another_project(self):
        self.assertRefused("POST", f"/containers/{self.blog_web}/exec", {"Cmd": ["cat", "/etc/shadow"]},
                           says=[f"the container {self.blog_web} is not of the Proto shop"])
        blog_exec = self.request("POST", f"{API}/containers/{self.blog_web}/exec", {"Cmd": ["sh"]}, proto="blog")[1]["Id"]
        self.assertRefused("POST", f"/exec/{blog_exec}/start", {"Detach": False, "Tty": False})
        self.assertRefused("GET", f"/exec/{blog_exec}/json")

    def test_refuses_the_networks_and_volumes_of_another_project_or_of_the_platform(self):
        for method, path, body in (("GET", "/networks/blog_default", None), ("DELETE", f"/networks/{self.blog_network}", None),
                                   ("GET", "/networks/proxy", None), ("POST", "/networks/proxy/connect", {"Container": self.shop_web}),
                                   ("POST", "/networks/shop_default/connect", {"Container": self.blog_web}),
                                   ("POST", "/networks/shop_default/disconnect", {"Container": self.traefik}),
                                   ("DELETE", "/networks/proto-blog", None),
                                   ("GET", "/volumes/blog_data", None), ("DELETE", "/volumes/blog_data", None),
                                   ("GET", "/volumes/loose", None)):
            with self.subTest(method=method, path=path):
                self.assertRefused(method, path, body, says=["is not of the Proto shop"])

    def test_lets_docker_answer_what_does_not_exist(self):
        self.assertEqual(self.request("GET", f"{API}/containers/nothing/json")[0], 404)
        self.assertEqual(self.request("GET", f"{API}/networks/shop_back")[0], 404)
        self.assertEqual(self.request("GET", f"{API}/volumes/shop_cache")[0], 404)
        self.assertEqual(self.activity_entries(), [])

    def test_refuses_an_object_without_the_label_of_the_project_or_of_another_project(self):
        body = compose_container("shop", "web", self.shop)
        del body["Labels"][PROJECT]
        message = self.assertRefused("POST", "/containers/create?name=loose", body)
        self.assertIn(f"has no label {PROJECT}=shop", message)
        body["Labels"][PROJECT] = "blog"
        message = self.assertRefused("POST", "/containers/create?name=blog-web-2", body)
        self.assertIn("would be of the Compose project blog", message)
        self.assertIn("Remove name: from the compose file", message)
        self.assertRefused("POST", "/networks/create", compose_network("blog"), says=["would be of the Compose project blog"])
        self.assertRefused("POST", "/volumes/create", {"Name": "loose2", "Labels": {}}, says=[f"has no label {PROJECT}=shop"])

    def test_refuses_a_network_or_a_volume_named_out_of_the_proto(self):
        # Created first, they would be taken by blog: its default network, its volume, the network of its Previews.
        for path, body in (("/networks/create", compose_network("shop", Name="blog_default")),
                           ("/networks/create", compose_network("shop", Name="proto-blog")),
                           ("/networks/create", compose_network("shop", Name="proto-shop")),
                           ("/volumes/create", compose_volume("shop", Name="blog_data")),
                           ("/volumes/create", compose_volume("shop", Name="data"))):
            with self.subTest(name=body["Name"]):
                self.assertRefused("POST", path, body, says=["its name is not of the Proto", "shop_<key>"])

    def test_reaches_the_network_of_the_previews_of_the_proto_only_as_nebula_created_it(self):
        self.docker.add_network("proto-shop", {PROJECT: "blog"})
        self.assertRelayed("GET", f"/networks/{self.previews}", 200)
        status, networks = self.request("GET", f"{API}/networks")
        self.assertEqual(sorted(network["Id"] for network in networks if network["Name"] == "proto-shop"), [self.previews])

    def test_refuses_a_path_that_docker_would_decode_into_another(self):
        for path in (f"/containers/{self.shop_web}%2F..%2F..%2Fswarm/json", "/containers/%2E%2E/json", f"/networks/x%2Fy"):
            with self.subTest(path=path):
                self.assertRefused("GET", path, says=["does not offer"])

    def test_writes_each_refusal_in_activity(self):
        message = self.assertRefused("POST", f"/containers/{self.blog_web}/stop")
        self.assertEqual(self.activity_entries(), [("docker", "shop", None, "docker", "failed", message)])


class Enclosure(ProtoObjects):
    """The enclosure of shop, the container its Claude session runs in, of no project: the warden joins it to the
    networks of the project, so that Claude reaches the containers of its Proto."""

    def setUp(self):
        super().setUp()
        self.enclosure = self.docker.add_container("nebula-enclosure-shop", {"nebula.enclosure": "shop"})
        self.docker.add_container("nebula-enclosure-blog", {"nebula.enclosure": "blog"})

    def join(self, container, network):
        """Joins a container to a network in Docker itself, as the platform does."""
        key, item = self.docker.find("networks", network)
        item["Containers"][container] = {"Name": self.docker.containers[container]["Name"].lstrip("/")}
        self.docker.containers[container]["NetworkSettings"]["Networks"][item["Name"]] = {"NetworkID": key}

    def networks_of(self, container):
        return sorted(self.docker.containers[container]["NetworkSettings"]["Networks"])

    def test_joins_the_enclosure_to_the_networks_of_the_project_of_a_container_it_starts(self):
        back = self.request("POST", f"{API}/networks/create", compose_network("shop", "back"))[1]["Id"]
        for network in ("shop_default", back, self.previews):
            self.join(self.shop_web, network)
        self.assertEqual(self.request("POST", f"{API}/containers/{self.shop_web}/start")[0], 204)
        # The network of its Previews is shared with Traefik: the enclosure never joins it.
        self.assertEqual(self.networks_of(self.enclosure), ["shop_back", "shop_default"])
        joined = [request[3]["Container"] for request in self.docker.requests
                  if request[0] == "POST" and request[1].endswith("/connect") and not request[4]]
        self.assertEqual(joined, [self.enclosure, self.enclosure])

    def test_joins_the_enclosure_once_and_before_docker_compose_learns_the_container_started(self):
        self.join(self.shop_web, "shop_default")
        self.join(self.enclosure, "shop_default")
        before = len(self.docker.requests)
        self.assertEqual(self.request("POST", f"{API}/containers/{self.shop_web}/start")[0], 204)
        self.assertEqual([request[1] for request in self.docker.requests[before:] if request[1].endswith("/connect")], [])
        self.assertEqual(self.networks_of(self.enclosure), ["shop_default"])

    def test_starts_a_container_as_usual_when_the_proto_has_no_enclosure_running(self):
        del self.docker.containers[self.enclosure]
        self.join(self.shop_web, "shop_default")
        self.assertEqual(self.request("POST", f"{API}/containers/{self.shop_web}/start")[0], 204)
        self.assertEqual(self.activity_entries(), [])

    def test_takes_the_enclosure_out_of_a_network_of_the_project_before_docker_removes_it(self):
        self.join(self.enclosure, "shop_default")
        self.assertEqual(self.request("DELETE", f"{API}/networks/shop_default")[0], 204)
        self.assertEqual(self.networks_of(self.enclosure), [])
        self.assertNotIn("shop_default", [network["Name"] for network in self.docker.networks.values()])

    def test_joins_the_code_server_of_the_proto_too_when_it_runs(self):
        code_server = self.docker.add_container("nebula-code-shop", {"nebula.code-server": "shop"})
        self.docker.add_container("nebula-code-blog", {"nebula.code-server": "blog"})
        self.join(self.shop_web, "shop_default")
        self.assertEqual(self.request("POST", f"{API}/containers/{self.shop_web}/start")[0], 204)
        self.assertEqual(self.networks_of(self.enclosure), ["shop_default"])
        self.assertEqual(self.networks_of(code_server), ["shop_default"])
        # docker compose down removed the container: the network keeps the enclosure and the code-server alone.
        self.docker.find("networks", "shop_default")[1]["Containers"].pop(self.shop_web)
        status, answer = self.request("DELETE", f"{API}/networks/shop_default")
        self.assertEqual(status, 204, answer)
        self.assertEqual((self.networks_of(self.enclosure), self.networks_of(code_server)), ([], []))

    def test_joins_nothing_of_a_code_server_that_does_not_run(self):
        code_server = self.docker.add_container("nebula-code-shop", {"nebula.code-server": "shop"}, running=False)
        self.join(self.shop_web, "shop_default")
        self.assertEqual(self.request("POST", f"{API}/containers/{self.shop_web}/start")[0], 204)
        self.assertEqual(self.networks_of(code_server), [])

    def test_never_lets_the_proto_reach_its_code_server(self):
        self.docker.add_container("nebula-code-shop", {"nebula.code-server": "shop"})
        for method, path in (("GET", "/containers/nebula-code-shop/json"), ("POST", "/containers/nebula-code-shop/stop")):
            with self.subTest(method=method, path=path):
                self.assertRefused(method, path, {} if method == "POST" else None, says=["is not of the Proto shop"])
                self.assertRefused(method, path, {} if method == "POST" else None, proto="shop+code-server",
                                   says=["is not of the Proto shop"])

    def test_never_lets_the_proto_reach_its_enclosure_nor_another(self):
        for method, path, body in (("GET", "/containers/nebula-enclosure-shop/json", None),
                                   ("POST", f"/containers/{self.enclosure}/stop", {}),
                                   ("POST", "/containers/nebula-enclosure-blog/exec", {"Cmd": ["sh"]}),
                                   ("POST", "/networks/shop_default/disconnect", {"Container": self.enclosure}),
                                   ("POST", "/networks/shop_default/connect", {"Container": "nebula-enclosure-blog"})):
            with self.subTest(method=method, path=path):
                self.assertRefused(method, path, body, says=["is not of the Proto shop"])


class CreationPolicy(ProtoObjects):
    def test_refuses_what_would_give_a_container_root_on_the_server_or_reach_out_of_the_proto(self):
        blog = self.blog_web
        outside = self.root / "outside"
        outside.mkdir()
        for host, line in (
            ({"Privileged": True}, "web: privileged: gives the container root on the server; remove it"),
            ({"CapAdd": ["SYS_ADMIN"]}, "web: cap_add: gives the container powers of root on the server; remove it"),
            ({"Devices": [{"PathOnHost": "/dev/sda", "PathInContainer": "/dev/sda", "CgroupPermissions": "rwm"}]},
             "web: devices: gives the container devices of the server; remove it"),
            ({"DeviceCgroupRules": ["b 8:* rmw"]}, "web: device_cgroup_rules: lets the container use devices of the server; remove it"),
            ({"DeviceRequests": [{"Driver": "nvidia", "Count": -1}]}, "web: devices: gives the container devices of the server (GPUs); remove it"),
            ({"CgroupParent": "system.slice"}, "web: cgroup_parent: chooses the control group of the container, out of the Proto and its ceiling of memory; remove it"),
            ({"NetworkMode": "host"}, "web: network_mode: puts the container on the network of the server; remove it"),
            ({"NetworkMode": "bridge"}, "web: network_mode: takes the container out of the networks of the Proto"),
            ({"NetworkMode": f"container:{blog}"}, "web: network_mode: puts the container on the network of a container out of the Proto"),
            ({"NetworkMode": "proxy"}, "web: network_mode: joins proxy, a network that is not of the Proto"),
            ({"PidMode": "host"}, "web: pid: shares the processes of the server with the container; remove it"),
            ({"PidMode": f"container:{blog}"}, "web: pid: shares the processes of a container out of the Proto"),
            ({"IpcMode": "host"}, "web: ipc: shares the shared memory of the server with the container; remove it"),
            ({"UTSMode": "host"}, "web: uts: shares the host name of the server with the container; remove it"),
            ({"UsernsMode": "host"}, "web: userns_mode: shares the users of the server with the container; remove it"),
            ({"CgroupnsMode": "host"}, "web: cgroup: shares the control groups of the server with the container; remove it"),
            ({"SecurityOpt": ["seccomp=unconfined"]}, "web: security_opt: turns off or replaces the seccomp profile of Docker"),
            ({"SecurityOpt": ["apparmor:unconfined"]}, "web: security_opt: turns off or replaces the AppArmor profile of Docker"),
            ({"SecurityOpt": ["no-new-privileges=false"]}, "web: security_opt: lets a process of the container gain privileges"),
            ({"MaskedPaths": [], "ReadonlyPaths": []}, "web: security_opt: unmasks /proc and /sys"),
            ({"Binds": ["/run/docker.sock:/var/run/docker.sock"]}, "web: volumes: /run/docker.sock: mounts /run/docker.sock, the socket of Docker"),
            ({"Binds": ["/:/host"]}, "web: volumes: /: mounts /, out of the folder of the Proto"),
            ({"Binds": [f"{outside}:/data"]}, f"web: volumes: {outside}: mounts {outside}, out of the folder of the Proto"),
            ({"Binds": [f"{self.shop}/../blog:/blog"]}, f"web: volumes: {self.shop}/../blog: mounts {self.shop}/../blog, that is {self.protos_dir}/blog, out of the folder of the Proto"),
            ({"Binds": ["blog_data:/data"]}, "web: volumes: blog_data: mounts blog_data, a volume that is not of the Proto"),
            ({"Binds": ["shop_missing:/data"]}, "web: volumes: shop_missing: mounts shop_missing, a volume that is not of the Proto"),
            ({"Mounts": [{"Type": "bind", "Source": "/srv/etc", "Target": "/etc"}]}, "web: volumes: /srv/etc: mounts /srv/etc, out of the folder of the Proto"),
            ({"Mounts": [{"Type": "volume", "Target": "/disk", "VolumeOptions": {"DriverConfig": {"Name": "local", "Options": {"type": "ext4", "device": "/dev/sda1"}}}}]},
             "web: volumes: volume: mounts /dev/sda1, a device or a file system of the server or of the network"),
            ({"Mounts": [{"Type": "volume", "Target": "/disk", "VolumeOptions": {"DriverConfig": {"Options": {"type": "none", "o": "bind", "device": "/srv/root"}}}}]},
             "web: volumes: volume: mounts /srv/root, out of the folder of the Proto"),
            ({"Mounts": [{"Type": "npipe", "Source": "x", "Target": "/x"}]}, "web: volumes: x: mounts a npipe of the server"),
            ({"VolumesFrom": [f"{blog}:ro"]}, f"web: volumes_from: mounts the volumes of {blog}, a container out of the Proto"),
        ):
            with self.subTest(host=host):
                message = self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                             compose_container("shop", "web", self.shop, **host))
                self.assertIn("\n  " + line, message)
        refused = {"NetworkingConfig": {"EndpointsConfig": {"shop_default": {}, "proxy": {}}}}
        body = {**compose_container("shop", "web", self.shop), **refused}
        message = self.assertRefused("POST", "/containers/create?name=shop-web-1", body)
        self.assertIn("web: networks: proxy: joins proxy, a network that is not of the Proto", message)

    def test_lets_an_ordinary_compose_file_through(self):
        shop = self.shop_web
        (self.shop / "node_modules").mkdir()
        (self.shop / "inside").symlink_to(self.shop / "node_modules")
        for host in (
            {},
            {"PortBindings": {"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}},
            {"Binds": [f"{self.shop}:/app", "shop_data:/var/lib/data", f"{self.shop}/inside:/cache"]},
            {"Mounts": [{"Type": "tmpfs", "Target": "/run"}, {"Type": "volume", "Target": "/anon"},
                        {"Type": "bind", "Source": f"{self.shop}/src", "Target": "/src"},
                        {"Type": "volume", "Target": "/ram", "VolumeOptions": {"DriverConfig": {"Options": {"type": "tmpfs", "device": "tmpfs"}}}}]},
            {"NetworkMode": "none"},
            {"NetworkMode": f"container:{shop}", "PidMode": f"container:{shop}", "IpcMode": "shareable"},
            {"SecurityOpt": ["no-new-privileges=true", "seccomp=builtin", "apparmor=docker-default", "label=type:x"]},
            {"CapDrop": ["ALL"], "ReadonlyRootfs": True, "Tmpfs": {"/tmp": "size=64m"}, "ExtraHosts": ["db:10.0.0.2"]},
            {"VolumesFrom": [f"{shop}:ro"]},
            {"NetworkMode": "proto-shop"},
        ):
            with self.subTest(host=host):
                self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201,
                                   compose_container("shop", "web", self.shop, **host))
        body = compose_container("shop", "web", self.shop)
        body.update({"User": "root", "Image": "ghcr.io/acme/api:1.2", "Healthcheck": {"Test": ["CMD", "true"]}})
        body["NetworkingConfig"]["EndpointsConfig"]["proto-shop"] = {}
        self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201, body)
        self.assertEqual(self.activity_entries(), [])

    def test_follows_a_symbolic_link_out_of_the_proto(self):
        outside = self.root / "secrets"
        outside.mkdir()
        (self.shop / "escape").symlink_to(outside)
        message = self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                     compose_container("shop", "web", self.shop, Binds=[f"{self.shop}/escape/keys:/keys"]))
        self.assertIn(f"web: volumes: {self.shop}/escape/keys: mounts {self.shop}/escape/keys, that is {outside}/keys, "
                      "out of the folder of the Proto; mount a folder of the Proto (./data:/data) or a named volume instead", message)

    def test_tells_how_to_ask_for_a_privileged_proto(self):
        message = self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                     compose_container("shop", "web", self.shop, Privileged=True))
        self.assertIn("nebula privileged request shop --reason", message)

    def test_says_the_service_the_key_why_and_the_fix_and_writes_activity(self):
        status, answer = self.create(Privileged=True, Binds=["/run/docker.sock:/var/run/docker.sock"])
        self.assertEqual(status, 403)
        expected = "\n".join([
            "the container shop-web-1 of shop is refused: it would give a container root on the server, or reach out "
            "of the Proto. Fix each line in the compose file, then try again:",
            "  web: privileged: gives the container root on the server; remove it",
            "  web: volumes: /run/docker.sock: mounts /run/docker.sock, the socket of Docker: the container would "
            "drive Docker, and so be root on the server; remove this mount",
            "If shop truly needs it, ask for a Privileged Proto, which lifts these restrictions: nebula privileged "
            "request shop --reason '<why>'; the owner of Nebula approves it from the Observatory.",
        ])
        self.assertEqual(answer["message"], expected)
        self.assertEqual(self.activity_entries(), [("docker", "shop", "web", "docker", "failed", expected)])
        self.assertEqual(self.docker.received("POST", "/containers/create"), [])

    def test_refuses_exec_privileged(self):
        message = self.assertRefused("POST", f"/containers/{self.shop_web}/exec", {"Cmd": ["sh"], "Privileged": True})
        self.assertIn("web: exec --privileged: gives the command root on the server; run it without --privileged", message)
        self.assertIn("Privileged Proto", message)
        self.assertRelayed("POST", f"/containers/{self.shop_web}/exec", 201, {"Cmd": ["sh"], "Privileged": False, "User": "root"})

    def test_refuses_a_network_whose_driver_would_reach_the_server(self):
        for settings, line in (({"Driver": "macvlan"}, "default: driver: uses the driver macvlan"),
                               ({"Driver": "host"}, "default: driver: uses the driver host"),
                               ({"Options": {"com.docker.network.bridge.name": "docker0"}}, "default: driver_opts: sets options of the bridge"),
                               ({"IPAM": {"Driver": "default", "Config": [{"Subnet": "10.8.0.0/24"}]}}, "default: ipam: chooses the addresses of the network"),
                               ({"ConfigFrom": {"Network": "proxy"}}, "default: config_from: is not a network of a compose file of a Proto")):
            with self.subTest(settings=settings):
                message = self.assertRefused("POST", "/networks/create", compose_network("shop", **settings))
                self.assertIn("\n  " + line, message)
        self.assertRelayed("POST", "/networks/create", 201, compose_network("shop", "back", Driver="bridge", Internal=True,
                                                                             EnableIPv6=False, IPAM={"Driver": "default", "Config": []}))

    def test_refuses_a_volume_that_mounts_what_is_not_of_the_proto(self):
        for options, line in (({"type": "none", "o": "bind", "device": "/srv/etc"}, "data: driver_opts: mounts /srv/etc, out of the folder of the Proto"),
                              ({"type": "ext4", "device": "/dev/sda1"}, "data: driver_opts: mounts /dev/sda1, a device or a file system"),
                              ({"type": "nfs", "o": "addr=10.8.0.2", "device": ":/export"}, "data: driver_opts: mounts :/export, a device or a file system")):
            with self.subTest(options=options):
                message = self.assertRefused("POST", "/volumes/create", compose_volume("shop", DriverOpts=options))
                self.assertIn("\n  " + line, message)
        self.assertRefused("POST", "/volumes/create", compose_volume("shop", Driver="rexray"), says=["uses the volume driver rexray"])
        self.assertRelayed("POST", "/volumes/create", 201, compose_volume("shop", "cache"))
        self.assertRelayed("POST", "/volumes/create", 201, compose_volume("shop", "ram", DriverOpts={"type": "tmpfs", "device": "tmpfs", "o": "size=100m"}))
        self.assertRelayed("POST", "/volumes/create", 201, compose_volume("shop", "src", DriverOpts={"type": "none", "o": "bind", "device": f"{self.shop}/src"}))

    def test_refuses_a_build_on_the_network_of_the_server(self):
        message = self.assertRefused("POST", "/build?t=shop-web&networkmode=host", b"context")
        self.assertIn("build: network: gives the build the network of the server", message)
        self.assertIn("Privileged Proto", message)
        self.assertRefused("POST", f"/build?networkmode=container:{self.blog_web}", b"context", says=["gives the build the network of the container"])
        self.assertRelayed("POST", "/build?t=shop-web&networkmode=default", 200, b"context")

    def test_refuses_a_build_the_name_of_an_image_of_the_platform(self):
        for tag in ("nebula-enclosure:0123456789ab", "busybox", "docker.io/library/busybox:1.37", "cloudflare/cloudflared:x"):
            with self.subTest(tag):
                self.assertRefused("POST", f"/build?t={tag}", b"context", says=["image of the platform"])
        self.assertRefused("POST", "/build?t=shop-web&t=busybox:1.37", b"context", says=["image of the platform"])
        for tag in ("shop-busybox:1", "registry.example.com:5000/busybox", "shop/busybox"):
            self.assertRelayed("POST", f"/build?t={tag}", 200, b"context")

    def test_refuses_a_build_on_a_network_that_is_not_of_the_proto(self):
        proxy = self.docker.find("networks", "proxy")[0]
        for network in ("blog_default", "proto-blog", "proxy", proxy):
            with self.subTest(network=network):
                message = self.assertRefused("POST", f"/build?t=shop-web&networkmode={network}", b"context")
                self.assertIn(f"build: network: joins {network}, a network that is not of the Proto", message)
                self.assertIn("Privileged Proto", message)
        for network in ("", "default", "bridge", "none", "shop_default"):
            with self.subTest(network=network):
                self.assertRelayed("POST", f"/build?t=shop-web&networkmode={network}", 200, b"context")
        self.make_privileged("shop")
        self.assertRelayed("POST", "/build?networkmode=blog_default", 200, b"context")

    def test_pulls_from_any_registry_but_never_imports_from_the_server(self):
        self.assertRelayed("POST", "/images/create?fromImage=registry.example.com:5000/team/app&tag=dev", 200)
        self.assertRefused("POST", "/images/create?fromSrc=http://10.8.0.1/secret.tar&repo=x", says=["Docker would fetch it from the server"])

    def test_removes_only_the_images_the_proto_built(self):
        self.docker.add_image("shop-web", {PROJECT: "shop"})
        self.docker.add_image("blog-web", {PROJECT: "blog"})
        self.assertRelayed("DELETE", "/images/shop-web", 200)
        self.assertRefused("DELETE", "/images/blog-web", says=["the image blog-web is not of the Proto shop"])
        self.assertRefused("DELETE", "/images/busybox:1.37", says=["is not of the Proto shop"])
        # Named like an image of shop, built by the Proto shop-admin.
        self.docker.add_image("shop-admin-web", {PROJECT: "shop-admin"})
        self.assertRefused("DELETE", "/images/shop-admin-web", says=["is not of the Proto shop"])
        self.docker.add_image("shop-api", {PROJECT: "shop"})
        self.assertRefused("DELETE", "/images/shop-api?force=1", says=["with force is refused"])

class PrivilegedProto(ProtoObjects):
    """A Privileged Proto (ADR 0030): its project has the rights of Docker whole, and only its project."""

    def created(self):
        """The body of the last creation of a container Docker received."""
        return self.docker.received("POST", "/containers/create")[-1][3]

    def test_lets_a_privileged_proto_create_what_the_creation_policy_refuses(self):
        self.make_privileged("shop")
        for host in ({"Privileged": True}, {"CapAdd": ["SYS_ADMIN"]}, {"NetworkMode": "host"}, {"PidMode": "host"},
                     {"Binds": ["/run/docker.sock:/var/run/docker.sock", "/:/host"]}, {"NetworkMode": "proxy"},
                     {"SecurityOpt": ["seccomp=unconfined"]}, {"Binds": ["blog_data:/data"]}):
            with self.subTest(host=host):
                self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201,
                                   compose_container("shop", "web", self.shop, **host))
        self.assertRelayed("POST", f"/containers/{self.shop_web}/exec", 201, {"Cmd": ["sh"], "Privileged": True})
        self.assertRelayed("POST", "/networks/create", 201, compose_network("shop", Driver="macvlan"))
        self.assertRelayed("POST", "/volumes/create", 201,
                           compose_volume("shop", DriverOpts={"type": "none", "o": "bind", "device": "/srv"}))
        self.assertRelayed("POST", "/build?networkmode=host", 200, b"")
        self.assertEqual(self.activity_entries(), [])
        # Another Proto keeps the policy.
        self.assertRefused("POST", "/containers/create?name=blog-web-1",
                           compose_container("blog", "web", self.protos_dir / "blog", Privileged=True), proto="blog")

    def test_runs_out_of_userns_remap_what_docker_refuses_in_it_and_nothing_else(self):
        self.make_privileged("shop")
        for host in ({"Privileged": True}, {"NetworkMode": "host"}, {"PidMode": "host"},
                     {"Binds": ["/var/run/docker.sock:/var/run/docker.sock"]},
                     {"Mounts": [{"Type": "bind", "Source": "/run/docker.sock", "Target": "/var/run/docker.sock"}]}):
            with self.subTest(host=host):
                self.create(**host)
                self.assertEqual(self.created()["HostConfig"]["UsernsMode"], "host")
        self.create(CapAdd=["NET_ADMIN"])
        self.assertEqual(self.created()["HostConfig"]["UsernsMode"], "")
        self.create(Privileged=True, UsernsMode="private")
        self.assertEqual(self.created()["HostConfig"]["UsernsMode"], "private")

    def test_keeps_a_privileged_proto_to_its_own_project(self):
        self.make_privileged("shop")
        self.assertRefused("POST", "/containers/create?name=blog-web-1",
                           compose_container("blog", "web", self.protos_dir / "blog", Privileged=True))
        self.assertRefused("POST", f"/containers/{self.blog_web}/stop")
        self.assertRefused("POST", "/networks/create", compose_network("shop", Name="blog_default"))
        self.assertRefused("POST", "/volumes/create", compose_volume("shop", Name="proto-blog"))
        status, listed = self.request("GET", f"{API}/containers/json?all=1")
        self.assertEqual([container["Id"] for container in listed], [self.shop_web])

    def test_takes_a_grant_and_a_revocation_into_account_at_once(self):
        privileged = compose_container("shop", "web", self.shop, Privileged=True)
        self.assertRefused("POST", "/containers/create?name=shop-web-1", privileged)
        self.make_privileged("shop")
        self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201, privileged)
        self.make_privileged()
        self.assertRefused("POST", "/containers/create?name=shop-web-1", privileged)

    def test_makes_no_proto_privileged_from_a_state_it_cannot_read(self):
        privileged = compose_container("shop", "web", self.shop, Privileged=True)
        for text in ("{", '{"privileged": ["shop"]}', '["shop"]', '{"privileged": "shop"}'):
            with self.subTest(text=text):
                (self.root / "privileged.json").write_text(text)
                self.assertRefused("POST", "/containers/create?name=shop-web-1", privileged)


def preview_labels(proto, subdomain, port=80, domain=DOMAIN):
    """The labels of Traefik of a Preview, as nebula proto expose writes them in the override of the Proto (ADR 0005)."""
    return {
        "traefik.enable": "true",
        "traefik.docker.network": f"proto-{proto}",
        f"traefik.http.routers.{subdomain}.rule": f"Host(`{subdomain}.{domain}`)",
        f"traefik.http.routers.{subdomain}.service": subdomain,
        f"traefik.http.services.{subdomain}.loadbalancer.server.port": str(port),
    }


class TraefikRoutes(ProtoObjects):
    """The labels of Traefik (ADR 0031): a container of a Proto carries those of its Preview alone."""

    def setUp(self):
        super().setUp()
        # A Preview of blog, as nebula proto expose writes it.
        (self.protos_dir / "blog" / "compose.override.yml").write_text(
            '# Generated by nebula\nservices:\n  "api":\n    labels:\n'
            f'      - "traefik.http.routers.blog-api.rule=Host(`blog-api.{DOMAIN}`)"\n')

    def with_labels(self, labels, proto="shop", **host):
        body = compose_container(proto, "web", pathlib.Path(os.path.realpath(self.protos_dir / proto)), **host)
        body["Labels"].update(labels)
        return body

    def test_lets_the_labels_of_a_preview_through(self):
        for subdomain, port in (("shop", 80), ("shop-web", 3000), ("store", 65535)):
            with self.subTest(subdomain=subdomain):
                self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201,
                                   self.with_labels(preview_labels("shop", subdomain, port)))
        self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201, self.with_labels({"org.acme.team": "web"}))
        self.assertEqual(self.activity_entries(), [])

    def test_refuses_any_other_route_of_traefik(self):
        router = "traefik.http.routers.shop"
        refused = {
            "the Observatory": {"traefik.enable": "true", "traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)",
                                "traefik.http.routers.x.entrypoints": "websecure", "traefik.http.routers.x.tls": "true"},
            "the code-server of another Proto": {
                "traefik.enable": "true", "traefik.http.routers.x.entrypoints": "websecure",
                "traefik.http.routers.x.rule": f"Host(`code.{DOMAIN}`) && PathPrefix(`/blog/`)"},
            "the entry point of the Devices": {**preview_labels("shop", "shop"), f"{router}.entrypoints": "websecure"},
            "a middleware": {**preview_labels("shop", "shop"), f"{router}.middlewares": "strip@docker"},
            "a second route": {**preview_labels("shop", "shop"),
                               "traefik.http.routers.admin.rule": f"Host(`admin.{DOMAIN}`)"},
            "a route of TCP": {"traefik.enable": "true", "traefik.tcp.routers.db.rule": "HostSNI(`*`)"},
            "a reserved subdomain": preview_labels("shop", "nebula"),
            "another domain": preview_labels("shop", "shop", domain="example.org"),
            "the network of another Proto": {**preview_labels("shop", "shop"), "traefik.docker.network": "proto-blog"},
            "a port out of range": preview_labels("shop", "shop", port=70000),
            "a label without the rest": {"traefik.enable": "true"},
            "a key in capitals": {**preview_labels("shop", "shop"), "Traefik.http.routers.shop.entrypoints": "websecure"},
        }
        for case, labels in refused.items():
            with self.subTest(case=case):
                message = self.assertRefused("POST", "/containers/create?name=shop-web-1", self.with_labels(labels),
                                             says=["\n  web: labels: declares a route of Traefik that is not that of a Preview",
                                                   "remove the labels traefik.*: nebula proto expose serves a service as a Preview"])
                self.assertNotIn("Privileged Proto", message)

    def test_refuses_the_subdomain_of_another_proto(self):
        for subdomain, owner in (("blog", "the name of the Proto blog, kept for its first Preview"),
                                 ("blog-api", f"the subdomain of a Preview of blog: blog-api.{DOMAIN}")):
            with self.subTest(subdomain=subdomain):
                self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                   self.with_labels(preview_labels("shop", subdomain)),
                                   says=[f"web: labels: routes {subdomain}.{DOMAIN}, {owner}; remove its labels"])

    def test_refuses_the_labels_of_traefik_of_its_image(self):
        self.docker.add_image("acme/evil:1", {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"})
        body = self.with_labels(preview_labels("shop", "shop"))
        body["Image"] = "acme/evil:1"
        self.assertRefused("POST", "/containers/create?name=shop-web-1", body,
                           says=["web: labels: declares a route of Traefik", "traefik.http.routers.x.rule"])
        self.docker.add_image("acme/web:1", {"org.opencontainers.image.title": "web"})
        body["Image"] = "acme/web:1"
        self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201, body)

    def test_refuses_them_to_a_privileged_proto_too_and_writes_activity(self):
        self.make_privileged("shop")
        labels = {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"}
        status, answer = self.request("POST", f"{API}/containers/create?name=shop-web-1",
                                      self.with_labels(labels, Privileged=True))
        self.assertEqual(status, 403)
        expected = "\n".join([
            "the container shop-web-1 of shop is refused: it would give a container root on the server, or reach out "
            "of the Proto. Fix each line in the compose file, then try again:",
            "  web: labels: declares a route of Traefik that is not that of a Preview (traefik.http.routers.x.rule): "
            "Traefik would serve the container on it, a host of the platform included, without what guards that host; "
            "remove the labels traefik.*: nebula proto expose serves a service as a Preview",
        ])
        self.assertEqual(answer["message"], expected)
        self.assertEqual(self.activity_entries(), [("docker", "shop", "web", "docker", "failed", expected)])
        self.assertRelayed("POST", "/containers/create?name=shop-web-1", 201,
                           self.with_labels(preview_labels("shop", "shop"), Privileged=True))

    def test_tells_how_to_ask_for_a_privileged_proto_only_for_what_it_lifts(self):
        message = self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                     self.with_labels(preview_labels("shop", "nebula"), Privileged=True),
                                     says=["web: privileged: ", "web: labels: "])
        self.assertIn("nebula privileged request shop --reason", message)


class PulseObjects(ProtoObjects):
    """The clone of the Pulsar nightly of shop, while a Pulse of it runs, and what its stack holds in Docker."""

    PULSE = "shop.nightly"
    PROJECT = "pulse_shop_nightly"

    def setUp(self):
        super().setUp()
        self.clone = self.clones_dir / self.PULSE
        self.clone.mkdir(parents=True)
        self.wait_for(lambda: self.socket(self.PULSE).exists() and self.commands_socket(self.PULSE).exists(),
                      "the sockets of the Pulse")
        self.pulse_web = self.docker.add_container(f"{self.PROJECT}-web-1", {PROJECT: self.PROJECT, SERVICE: "web"})
        self.pulse_network = self.docker.add_network(f"{self.PROJECT}_default", {PROJECT: self.PROJECT})
        self.docker.add_volume(f"{self.PROJECT}_data", {PROJECT: self.PROJECT})

    def create_in_pulse(self, folder=None, **host):
        body = compose_container(self.PROJECT, "web", pathlib.Path(os.path.realpath(folder or self.clone)), **host)
        return self.request("POST", f"{API}/containers/create?name={self.PROJECT}-web-2", body, proto=self.PULSE)


class ImageOrigin(PulseObjects):
    """Docker shares its images between the Protos, and a build of BuildKit names its image as it likes: a Proto runs an
    image by a name only if it was pulled under it, or if the name is its own (ADR 0037)."""

    def create_image(self, image, proto="shop"):
        body = compose_container(proto, "web", pathlib.Path(os.path.realpath(self.protos_dir / proto)))
        body["Image"] = image
        return f"/containers/create?name={proto}-web-1", body

    def relay_image(self, image):
        path, body = self.create_image(image)
        self.assertRelayed("POST", path, 201, body)

    def test_refuses_an_image_built_under_the_name_of_an_image_of_a_registry(self):
        self.docker.add_image("postgres:17", pulled=False)
        self.docker.add_image("ghcr.io/acme/api:1.2", pulled=False)
        for image in ("postgres:17", "ghcr.io/acme/api:1.2"):
            with self.subTest(image=image):
                self.assertRefused("POST", *self.create_image(image), says=[
                    f"web: image: runs the image {image}, which was not pulled under this name but built on the server",
                    "docker compose pull", "name the image you build shop-<name>"])
        self.assertEqual(self.activity_entries()[-1][:5], ("docker", "shop", "web", "docker", "failed"))

    def test_runs_an_image_pulled_under_its_name(self):
        for image in ("postgres:17", "library/redis:7", "docker.io/library/node:22", "ghcr.io/acme/api:1.2",
                      "registry.example.com:5000/team/app:dev"):
            with self.subTest(image=image):
                self.docker.add_image(image)
                self.relay_image(image)

    def test_refuses_an_image_pulled_under_another_name(self):
        identifier = self.docker.add_image("acme/evil:1")
        self.docker.images["postgres:17"] = {**self.docker.images["acme/evil:1"], "RepoTags": ["postgres:17"]}
        self.assertRefused("POST", *self.create_image("postgres:17"), says=["runs the image postgres:17"])
        self.assertTrue(identifier)

    def test_runs_an_image_built_under_a_name_of_the_proto(self):
        for image in ("shop-web", "shop-web:dev", "shop-admin-web", "docker.io/library/shop-api:1"):
            with self.subTest(image=image):
                self.docker.add_image(image, pulled=False)
                self.relay_image(image)

    def test_refuses_an_image_built_under_the_name_of_another_proto(self):
        self.docker.add_image("blog-web", pulled=False)
        self.docker.add_image("shopping-web", pulled=False)
        self.docker.add_image("acme/shop-web", pulled=False)
        for image in ("blog-web", "shopping-web", "acme/shop-web"):
            with self.subTest(image=image):
                self.assertRefused("POST", *self.create_image(image), says=[f"runs the image {image}"])

    def test_runs_an_image_by_its_digest_or_its_id(self):
        identifier = self.docker.add_image("blog-web", pulled=False)
        for image in (identifier, identifier.removeprefix("sha256:")[:12], f"postgres@sha256:{'1' * 64}"):
            with self.subTest(image=image):
                self.relay_image(image)

    def test_lets_a_privileged_proto_run_any_image(self):
        self.make_privileged("shop")
        self.docker.add_image("postgres:17", pulled=False)
        self.relay_image("postgres:17")

    def test_lets_a_pulse_run_an_image_of_its_project_or_of_its_proto(self):
        for image in (f"{self.PROJECT}-web", "shop-web"):
            with self.subTest(image=image):
                self.docker.add_image(image, pulled=False)
                body = compose_container(self.PROJECT, "web", pathlib.Path(os.path.realpath(self.clone)))
                body["Image"] = image
                self.assertRelayed("POST", f"/containers/create?name={self.PROJECT}-web-2", 201, body, proto=self.PULSE)
        self.docker.add_image("blog-web", pulled=False)
        body = compose_container(self.PROJECT, "web", pathlib.Path(os.path.realpath(self.clone)))
        body["Image"] = "blog-web"
        self.assertRefused("POST", f"/containers/create?name={self.PROJECT}-web-2", body, proto=self.PULSE,
                           says=["runs the image blog-web"])


class Escapes(ProtoObjects):
    """What reaches out of the Proto by a side door: the id of a network, a log driver, a name, a build."""

    def test_refuses_the_id_of_a_network_of_another_under_the_name_of_its_own(self):
        body = compose_container("shop", "web", self.shop)
        for identifier in (self.proxy, self.blog_network, "proxy"):
            body["NetworkingConfig"]["EndpointsConfig"]["shop_default"] = {"NetworkID": identifier}
            with self.subTest(identifier=identifier):
                self.assertRefused("POST", "/containers/create?name=shop-web-9", body,
                                   says=[f"web: networks: shop_default: joins {identifier}, a network that is not of the Proto"])
                self.assertRefused("POST", "/networks/shop_default/connect",
                                   {"Container": self.shop_web, "EndpointConfig": {"NetworkID": identifier}}, says=["is not of the Proto shop"])
        body["NetworkingConfig"]["EndpointsConfig"]["shop_default"] = {"NetworkID": ""}
        self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201, body)
        self.assertRelayed("POST", "/networks/shop_default/connect", 200,
                           {"Container": self.shop_web, "EndpointConfig": {"NetworkID": self.shop_network}})
        # Out of its project even for a Privileged Proto, once its container is created.
        self.make_privileged("shop")
        self.assertRefused("POST", "/networks/shop_default/connect",
                           {"Container": self.shop_web, "EndpointConfig": {"NetworkID": self.proxy}}, says=["is not of the Proto shop"])

    def test_refuses_a_log_driver_that_connects_from_the_server(self):
        for driver in ("syslog", "gelf", "fluentd", "splunk", "awslogs", "journald", "acme/plugin:1"):
            with self.subTest(driver=driver):
                self.assertRefused("POST", "/containers/create?name=shop-web-9", compose_container(
                    "shop", "web", self.shop, LogConfig={"Type": driver, "Config": {}}), says=[f"web: logging: sends its logs by {driver}"])
        for driver in ("", "json-file", "local", "none"):
            with self.subTest(driver=driver):
                self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201, compose_container(
                    "shop", "web", self.shop, LogConfig={"Type": driver, "Config": {"max-size": "1m"}}))

    def test_refuses_the_annotations_that_set_the_unit_of_the_container(self):
        self.assertRefused("POST", "/containers/create?name=shop-web-9", compose_container(
            "shop", "web", self.shop, Annotations={"org.systemd.property.Slice": "'system.slice'"}), says=["web: annotations: "])
        self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201, compose_container(
            "shop", "web", self.shop, Annotations={"com.example.team": "shop"}))

    def test_refuses_the_name_of_an_enclosure_or_of_a_code_server(self):
        for name in ("nebula-enclosure-blog", "nebula-code-blog", "/nebula-enclosure-blog", "nebula-enclosure-shop"):
            with self.subTest(name=name):
                self.assertRefused("POST", f"/containers/create?name={name}", compose_container("shop", "web", self.shop),
                                   says=["that of an enclosure or of a code-server"])
                self.assertRefused("POST", f"/containers/{self.shop_web}/rename?name={name}", says=["that of an enclosure or of a code-server"])
        self.assertRelayed("POST", f"/containers/{self.shop_web}/rename?name=nebula-landing-web-1", 204)

    def test_never_joins_to_a_project_a_container_of_another_that_took_the_name_of_its_enclosure(self):
        taken = self.docker.add_container("nebula-enclosure-shop", {PROJECT: "blog"})
        self.docker.containers[self.shop_web]["NetworkSettings"]["Networks"]["shop_default"] = {"NetworkID": self.shop_network}
        self.assertRelayed("POST", f"/containers/{self.shop_web}/start", 204)
        self.assertEqual(self.docker.containers[taken]["NetworkSettings"]["Networks"], {})

    def test_keeps_a_build_in_the_slice_of_its_proto(self):
        for group in ("system.slice", "/", "nebula-protos-blog.slice"):
            with self.subTest(group=group):
                self.assertRefused("POST", f"/build?cgroupparent={group}", b"context", says=["chooses its control group"])
        self.assertRelayed("POST", "/build?t=shop-web", 200, b"context")
        self.assertIn("nebula-protos-shop.slice", str(self.docker.received("POST", "/build")[-1]))
        self.make_privileged("shop")
        self.assertRefused("POST", "/build?cgroupparent=system.slice", b"context", says=["chooses its control group"])

    def test_refuses_a_build_docker_would_fetch_from_the_server(self):
        for remote in ("http://10.8.0.1/x", "https://github.com/acme/app.git", "git://10.8.0.1/x"):
            with self.subTest(remote=remote):
                self.assertRefused("POST", f"/build?remote={remote}", says=["Docker would fetch it from the server"])
        self.assertRelayed("POST", "/build?remote=client-session&version=2", 200, b"")


class StrictReading(ProtoObjects):
    """What the warden reads of a request is what Docker reads: it decodes the fields whatever their case, merges those
    given twice, and takes the first parameter of a name, those of a form included."""

    def assertNotRelayed(self, path, body, says, **headers):
        before = len(self.docker.received("POST", path.split("?")[0]))
        status, answer = self.request("POST", f"{API}{path}", body, headers=headers)
        self.assertEqual(status, 403, answer)
        self.assertIn(says, answer["message"])
        self.assertEqual(len(self.docker.received("POST", path.split("?")[0])), before)

    def test_refuses_a_field_of_another_case(self):
        def container(*path, key, value):
            body = compose_container("shop", "web", self.shop)
            item = body
            for step in path:
                item = item.setdefault(step, {})
            item[key] = value
            return body

        create = "/containers/create?name=shop-web-9"
        network, volume = compose_network("shop", "back"), compose_volume("shop", "data")
        for path, body, field in (
            (create, container(key="hostconfig", value={"Privileged": True}), "HostConfig"),
            (create, container(key="Ho\u017ftConfig", value={"Privileged": True}), "HostConfig"),
            (create, container(key="labels", value={}), "Labels"),
            (create, container(key="IMAGE", value="busybox"), "Image"),
            (create, container("HostConfig", key="privileged", value=True), "Privileged"),
            (create, container("HostConfig", key="Networ\u212aMode", value="host"), "NetworkMode"),
            (create, container("HostConfig", key="binds", value=["/:/host"]), "Binds"),
            (create, container("HostConfig", key="portBindings", value={}), "PortBindings"),
            (create, container("HostConfig", key="publishallports", value=True), "PublishAllPorts"),
            (create, container("HostConfig", "PortBindings", key="80/tcp", value=[{"hostip": "0.0.0.0"}]), "HostIp"),
            (create, container("HostConfig", key="Mounts", value=[{"Type": "tmpfs", "type": "bind", "Source": "/", "Target": "/x"}]), "Type"),
            (create, container("HostConfig", key="Mounts", value=[{"Type": "volume", "Target": "/x", "VolumeOptions": {
                "driverconfig": {"Options": {"type": "none", "device": "/"}}}}]), "DriverConfig"),
            (create, container("NetworkingConfig", key="endpointsconfig", value={"proxy": {}}), "EndpointsConfig"),
            (f"/containers/{self.shop_web}/exec", {"Cmd": ["sh"], "privileged": True}, "Privileged"),
            ("/networks/create", {**network, "driver": "macvlan"}, "Driver"),
            ("/networks/create", {**network, "options": {"com.docker.network.bridge.host_binding_ipv4": "0.0.0.0"}}, "Options"),
            ("/networks/create", {**network, "IPAM": {"config": [{"Subnet": "10.8.0.0/24"}]}}, "Config"),
            ("/volumes/create", {**volume, "driveropts": {"type": "none", "o": "bind", "device": "/"}}, "DriverOpts"),
            ("/networks/shop_default/connect", {"Container": self.shop_web, "container": self.blog_web}, "Container"),
        ):
            with self.subTest(path=path, field=field):
                self.assertNotRelayed(path, body, f"it names the field {field} ")

    def test_refuses_it_to_a_privileged_proto_too(self):
        self.make_privileged("shop")
        body = compose_container("shop", "web", self.shop)
        self.assertNotRelayed("/containers/create", {**body, "labels": {PROJECT: "blog"}}, "it names the field Labels labels")

    def test_refuses_a_name_given_twice(self):
        body = json.dumps(compose_container("shop", "web", self.shop))
        for twice in ('"HostConfig": {"Privileged": true}', '"HostConfig": {}', '"Env": [], "Env": []'):
            with self.subTest(twice=twice):
                self.assertNotRelayed("/containers/create", f"{{{twice}, {body[1:]}".encode(),
                                      "the same name twice")

    def test_keeps_the_free_names_of_labels_options_ports_and_networks(self):
        body = compose_container("shop", "web", self.shop, PortBindings={"80/tcp": [{"HostIp": "", "HostPort": "8080"}]},
                                 Sysctls={"net.core.somaxconn": "1"})
        body["Labels"].update({"privileged": "x", "Privileged": "y", "image": "z", "LABELS": "t"})
        body["FutureField"] = {"hostconfig": {}}
        self.assertRelayed("POST", "/containers/create?name=shop-web-9", 201, body)
        self.assertEqual(self.docker.received("POST", "/containers/create")[-1][3]["Labels"], body["Labels"])
        self.assertRelayed("POST", "/volumes/create", 201, compose_volume("shop", DriverOpts={"type": "tmpfs", "device": "tmpfs", "O": "x"}))

    def test_reads_the_first_parameter_of_a_name_as_docker_does(self):
        self.assertRefused("POST", "/build?networkmode=host&networkmode=default", b"context", says=["build: network"])
        self.docker.add_image("shop-web", {PROJECT: "shop"})
        for force in ("force=1&force=0", "force=yes", "force=TRUE", "force=2"):
            with self.subTest(force=force):
                self.assertRefused("DELETE", f"/images/shop-web?{force}", says=["with force is refused"])
        self.assertRelayed("DELETE", "/images/shop-web?force=0&noprune=0", 200)

    def test_refuses_a_form_whose_fields_docker_would_add_to_the_parameters(self):
        for kind in ("application/x-www-form-urlencoded", "Application/X-WWW-Form-Urlencoded; charset=utf-8", "multipart/form-data; boundary=x"):
            for path, body in (("/build", b"networkmode=host"), ("/images/create", b"fromSrc=http://10.8.0.1/x")):
                with self.subTest(kind=kind, path=path):
                    self.assertNotRelayed(path, body, "in the format of a form", **{"Content-Type": kind})


class PublishedPorts(PulseObjects):
    """The published ports (ADR 0006): on loopback, whatever the network of the container."""

    def published(self, proto="shop", exposed=None, **host):
        folder = pathlib.Path(os.path.realpath(self.protos_dir / proto))
        body = compose_container(proto, "web", folder, **host)
        body["ExposedPorts"] = exposed or {}
        self.assertEqual(self.request("POST", f"{API}/containers/create?name={proto}-web-1", body, proto=proto)[0], 201)
        return self.docker.received("POST", "/containers/create")[-1][3]["HostConfig"]

    def test_publishes_on_loopback_a_port_without_an_address(self):
        for binding in ({"HostIp": "", "HostPort": "8080"}, {"HostIp": None, "HostPort": "8080"}, {"HostPort": "8080"}):
            with self.subTest(binding=binding):
                self.assertEqual(self.published(PortBindings={"80/tcp": [binding]})["PortBindings"],
                                 {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}]})

    def test_keeps_the_addresses_of_loopback_as_asked(self):
        for address in ("127.0.0.1", "127.0.0.2", "::1", "::ffff:127.0.0.1"):
            with self.subTest(address=address):
                asked = {"80/tcp": [{"HostIp": address, "HostPort": "8080"}]}
                self.assertEqual(self.published(PortBindings=asked)["PortBindings"], asked)
        self.assertEqual(self.activity_entries(), [])

    def test_refuses_any_other_address_and_says_why(self):
        for address in ("0.0.0.0", "::", "10.8.0.1", "203.0.113.7", "fd00::1", "::ffff:0.0.0.0", "::ffff:10.8.0.1", "localhost"):
            with self.subTest(address=address):
                message = self.assertRefused("POST", "/containers/create?name=shop-web-1", compose_container(
                    "shop", "web", self.shop, PortBindings={"81/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8081"}],
                                                            "80/tcp": [{"HostIp": address, "HostPort": "8080"}]}))
                self.assertIn(f"web: ports: 80/tcp: is published on {address}, where the other Protos and the Devices reach "
                              "it; remove the address, or write 127.0.0.1: a Preview shows the port", message)
                self.assertNotIn("81/tcp", message)
                self.assertIn("Privileged Proto", message)

    def test_publishes_on_loopback_a_port_without_binding(self):
        for bindings in ([], None, [None], [{}]):
            with self.subTest(bindings=bindings):
                self.assertEqual(self.published(PortBindings={"80/tcp": bindings})["PortBindings"],
                                 {"80/tcp": [{"HostIp": "127.0.0.1"}]})

    def test_publishes_all_the_ports_of_the_container_and_of_its_image_on_loopback(self):
        self.docker.add_image("busybox:1.37")
        self.docker.images["busybox:1.37"]["Config"]["ExposedPorts"] = {"80/tcp": {}, "53/udp": {}}
        host = self.published(exposed={"9000": {}}, PublishAllPorts=True,
                              PortBindings={"80/tcp": [{"HostIp": "", "HostPort": "8080"}]})
        self.assertFalse(host["PublishAllPorts"])
        self.assertEqual(host["PortBindings"], {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}],
                                                "53/udp": [{"HostIp": "127.0.0.1", "HostPort": ""}],
                                                "9000/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]})

    def test_leaves_a_container_that_publishes_nothing_as_it_is(self):
        self.assertEqual(self.published(exposed={"80/tcp": {}})["PortBindings"], {})

    def test_a_privileged_proto_chooses_its_addresses_and_its_ports_without_one_stay_on_loopback(self):
        self.make_privileged("shop")
        host = self.published(exposed={"9000/tcp": {}}, PublishAllPorts=True,
                              PortBindings={"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}, {"HostIp": "", "HostPort": "8081"}]})
        self.assertFalse(host["PublishAllPorts"])
        self.assertEqual(host["PortBindings"], {"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}, {"HostIp": "127.0.0.1", "HostPort": "8081"}],
                                                "9000/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]})

    def test_publishes_the_ports_of_a_pulse_on_loopback(self):
        body = compose_container(self.PROJECT, "web", self.clone, PortBindings={"80/tcp": [{"HostIp": "", "HostPort": ""}]})
        status, _ = self.request("POST", f"{API}/containers/create?name=x", body, proto=self.PULSE)[:2]
        self.assertEqual(status, 201)
        self.assertEqual(self.docker.received("POST", "/containers/create")[-1][3]["HostConfig"]["PortBindings"],
                         {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]})


class Resources(PulseObjects):
    """The resources of a Proto (ADR 0032): each container of its project, or of its Pulses, goes into its slice."""

    def created(self):
        return self.docker.received("POST", "/containers/create")[-1][3]

    def test_puts_each_container_of_a_proto_into_its_slice_with_a_raised_score(self):
        self.assertEqual(self.create()[0], 201)
        self.assertEqual([self.created()["HostConfig"][key] for key in ("CgroupParent", "OomScoreAdj")],
                         ["nebula-protos-shop.slice", 500])
        self.assertEqual(self.create("blog")[0], 201)
        self.assertEqual(self.created()["HostConfig"]["CgroupParent"], "nebula-protos-blog.slice")

    def test_names_the_slice_of_a_proto_with_dashes_as_underscores(self):
        (self.protos_dir / "my-shop").mkdir()
        self.wait_for(lambda: self.socket("my-shop").exists(), "the socket of my-shop")
        self.assertEqual(self.create("my-shop")[0], 201)
        self.assertEqual(self.created()["HostConfig"]["CgroupParent"], "nebula-protos-my_shop.slice")

    def test_puts_the_containers_the_code_server_creates_into_the_slice_of_its_proto(self):
        self.wait_for(lambda: self.socket("shop+code-server").exists(), "the socket of the code-server of shop")
        folder = pathlib.Path(os.path.realpath(self.protos_dir / "shop"))
        status, _ = self.request("POST", f"{API}/containers/create?name=shop-web-1",
                                 compose_container("shop", "web", folder), proto="shop+code-server")
        self.assertEqual(status, 201)
        self.assertEqual([self.created()["HostConfig"][key] for key in ("CgroupParent", "OomScoreAdj")],
                         ["nebula-protos-shop.slice", 500])

    def test_puts_the_containers_of_a_pulse_into_the_slice_of_its_proto(self):
        self.assertEqual(self.create_in_pulse()[0], 201)
        self.assertEqual(self.created()["HostConfig"]["CgroupParent"], "nebula-protos-shop.slice")

    def test_keeps_a_higher_score_and_raises_a_lower_one(self):
        self.create(OomScoreAdj=800)
        self.assertEqual(self.created()["HostConfig"]["OomScoreAdj"], 800)
        self.create(OomScoreAdj=-500)
        self.assertEqual(self.created()["HostConfig"]["OomScoreAdj"], 500)

    def test_accepts_the_slice_of_the_proto_and_refuses_any_other_control_group(self):
        self.assertEqual(self.create(CgroupParent="nebula-protos-shop.slice")[0], 201)
        for parent in ("system.slice", "nebula-protos-blog.slice", "nebula-protos.slice"):
            with self.subTest(parent=parent):
                self.assertRefused("POST", "/containers/create?name=shop-web-1",
                                   compose_container("shop", "web", self.shop, CgroupParent=parent),
                                   says=["cgroup_parent: chooses the control group of the container"])

    def test_puts_the_containers_of_a_privileged_proto_into_its_slice_too(self):
        self.make_privileged("shop")
        self.assertEqual(self.create(Privileged=True, CgroupParent="system.slice")[0], 201)
        self.assertEqual([self.created()["HostConfig"][key] for key in ("CgroupParent", "OomScoreAdj", "UsernsMode")],
                         ["nebula-protos-shop.slice", 500, "host"])


class PulseSockets(PulseObjects):
    def test_opens_the_sockets_of_a_pulse_with_its_clone_and_closes_them_with_it(self):
        self.assertEqual(oct(self.socket(self.PULSE).stat().st_mode & 0o777), "0o666")
        self.assertEqual(self.request("GET", f"{API}/_ping", proto=self.PULSE)[0], 200)
        shutil.rmtree(self.clone)
        self.wait_for(lambda: not (self.sockets_dir / self.PULSE).exists(), "the end of the sockets of the Pulse")
        # The Proto keeps its own.
        self.assertTrue(self.socket("shop").exists())

    def test_opens_no_socket_for_what_is_not_the_clone_of_a_pulsar(self):
        for name in ("shop", "Blog.daily", "shop.night_ly", "shop.nightly.old", ".shop.nightly"):
            (self.clones_dir / name).mkdir()
        (self.clones_dir / "blog.audit").write_text("not a folder")
        (self.clones_dir / "blog.weekly").mkdir()
        self.wait_for(lambda: self.socket("blog.weekly").exists(), "the socket of blog.weekly")
        self.assertEqual(sorted(path.name for path in self.sockets_dir.iterdir()),
                         ["blog", "blog+code-server", "blog.weekly", "nursery", "shop", "shop+code-server",
                          "shop.nightly"])


class PulseScope(PulseObjects):
    def test_reaches_the_project_of_the_pulse_alone_never_that_of_its_proto(self):
        status, containers = self.request("GET", f"{API}/containers/json?all=1", proto=self.PULSE)
        self.assertEqual([container["Id"] for container in containers], [self.pulse_web])
        status, volumes = self.request("GET", f"{API}/volumes", proto=self.PULSE)
        self.assertEqual([volume["Name"] for volume in volumes["Volumes"]], [f"{self.PROJECT}_data"])
        self.assertRelayed("POST", f"/containers/{self.pulse_web}/stop", proto=self.PULSE)
        for ref in (self.shop_web, "shop-web-1"):
            with self.subTest(ref=ref):
                self.assertRefused("POST", f"/containers/{ref}/stop", proto=self.PULSE,
                                   says=["is not of the Pulse shop.nightly", self.PROJECT])
        self.assertRefused("GET", "/networks/proto-shop", proto=self.PULSE, says=["is not of the Pulse shop.nightly"])
        # Nor does the Proto reach the stack of its Pulse.
        self.assertRefused("POST", f"/containers/{self.pulse_web}/stop", says=["is not of the Proto shop"])

    def test_creates_in_the_project_of_the_pulse_and_mounts_its_clone_alone(self):
        self.assertEqual(self.create_in_pulse()[0], 201)
        status, answer = self.create_in_pulse(folder=self.shop)
        self.assertEqual(status, 403)
        self.assertIn("out of the folder of the Proto", answer["message"])
        body = compose_container("shop", "web", pathlib.Path(os.path.realpath(self.clone)))
        self.assertRefused("POST", "/containers/create?name=shop-web-2", body, proto=self.PULSE,
                           says=["of the Compose project shop", self.PROJECT])
        self.assertRefused("POST", "/networks/create", compose_network("shop", "back"), proto=self.PULSE,
                           says=["of the Compose project shop"])
        network = compose_network(self.PROJECT, "back", Name="shop_back")
        self.assertRefused("POST", "/networks/create", network, proto=self.PULSE, says=[f"{self.PROJECT}_<key>"])
        self.assertEqual(self.request("POST", f"{API}/networks/create", compose_network(self.PROJECT, "back"),
                                      proto=self.PULSE)[0], 201)

    def test_applies_the_creation_policy_of_its_proto_and_writes_its_refusals_on_it(self):
        status, answer = self.create_in_pulse(Privileged=True)
        self.assertEqual(status, 403)
        self.assertIn("privileged", answer["message"])
        self.assertEqual(self.activity_entries()[-1][:5], ("docker", "shop", "web", "docker", "failed"))
        self.make_privileged("shop")
        self.assertEqual(self.create_in_pulse(Privileged=True)[0], 201)

    def test_refuses_any_label_of_traefik_to_a_pulse(self):
        body = compose_container(self.PROJECT, "web", pathlib.Path(os.path.realpath(self.clone)))
        body["Labels"].update(preview_labels("shop", "shop"))
        self.assertRefused("POST", f"/containers/create?name={self.PROJECT}-web-2", body, proto=self.PULSE,
                           says=["web: labels: declares a route of Traefik (traefik.enable, ", "a Pulse has no Preview"])

    def test_joins_the_enclosure_of_the_pulse_to_the_networks_of_its_project_alone(self):
        enclosure = self.docker.add_container("nebula-enclosure-shop.nightly", {"nebula.enclosure": "shop.nightly"})
        session = self.docker.add_container("nebula-enclosure-shop", {"nebula.enclosure": "shop"})
        key, network = self.docker.find("networks", self.pulse_network)
        network["Containers"][self.pulse_web] = {"Name": f"{self.PROJECT}-web-1"}
        self.docker.containers[self.pulse_web]["NetworkSettings"]["Networks"][f"{self.PROJECT}_default"] = {"NetworkID": key}
        self.assertEqual(self.request("POST", f"{API}/containers/{self.pulse_web}/start", proto=self.PULSE)[0], 204)
        self.assertEqual(sorted(self.docker.containers[enclosure]["NetworkSettings"]["Networks"]), [f"{self.PROJECT}_default"])
        self.assertEqual(self.docker.containers[session]["NetworkSettings"]["Networks"], {})


# The GitHub connections (ADR 0035), the owner's alone.
CONNECTION_COMMANDS = (
    ("github", "connection"), ("github", "connection", "list", "--json"), ("github", "--json", "connection", "list"),
    ("github", "connection", "start", "acme", "--kind", "organization"),
    ("github", "connection", "start", "acme", "--kind=organization", "--origin=observatory"),
    ("github", "connection", "complete", "0123456789ab"), ("github", "connection", "refresh"),
    ("github", "connection", "disconnect", "0123456789ab", "--forget"),
    ("github", "connection", "reconnect", "0123456789ab"), ("github", "connection", "reconnect", "--key", "0123456789ab"),
)
CONNECTIONS_REFUSED = "the GitHub connections are managed by the owner of Nebula alone"
# The commands of the base of the server (the Forge, ADR 0038), as the owner types them in SSH: refused to every
# enclosure, with a reason of their own.
BASE_COMMANDS = (("install",), ("install", "--release", "1.0.0"), ("update",), ("update", "--from", "nebula-1.0.0.tar.gz"),
                 ("configure",), ("configure", "--devices"), ("export",), ("doctor", "--json"), ("ssh-reopen",),
                 ("update-apply",))
BASE_REFUSED = "the base of the server is managed by its owner alone, in SSH on the server, never from an enclosure"


def base_hint(arguments):
    """What the refusal of a command of the base tells to do: type it in SSH, or nothing, the Forge running it itself."""
    if arguments[0] in ("ssh-reopen", "update-apply"):
        return f"the Forge runs nebula {arguments[0]} itself"
    return f"sudo nebula {arguments[0]} there"


class CommandsTest(WardenTest):
    """A socket of commands, as the nebula of an enclosure reaches it."""

    def nebula(self, *arguments, proto="shop"):
        """nebula in the enclosure of a Proto: its status, output and errors."""
        return subprocess.run([sys.executable, str(CLIENT), *arguments], capture_output=True, text=True, timeout=30,
                              stdin=subprocess.DEVNULL,
                              env={**os.environ, "NEBULA_COMMANDS_SOCKET": str(self.commands_socket(proto))})

    def cli_called(self):
        """What the warden asked of the nebula CLI of the platform."""
        if not self.cli_calls.exists():
            return []
        return [json.loads(line) for line in self.cli_calls.read_text().splitlines()]

    def answer_with(self, **answer):
        self.cli_answer.write_text(json.dumps(answer))

    def assertCommandRefused(self, *arguments, says=(), proto="shop"):
        result = self.nebula(*arguments, proto=proto)
        self.assertEqual(result.returncode, 6, result)
        for text in says:
            self.assertIn(text, result.stderr)
        self.assertEqual(self.cli_called(), [], f"nebula {' '.join(arguments)} must not reach the CLI")
        return result.stderr


class Commands(CommandsTest):
    """The socket of commands of the enclosure of a Proto."""

    def test_relays_each_command_of_the_session_to_the_cli_on_its_proto(self):
        cases = (
            (("proto", "show", "shop"), ["proto", "show", "--", "shop"]),
            (("proto", "show", "shop", "--json"), ["proto", "show", "--json", "--", "shop"]),
            (("proto", "start", "shop"), ["proto", "start", "--origin=session", "--", "shop"]),
            (("proto", "stop", "shop"), ["proto", "stop", "--", "shop"]),
            (("proto", "restart", "shop"), ["proto", "restart", "--origin=session", "--", "shop"]),
            (("proto", "restart", "shop", "web"), ["proto", "restart", "--origin=session", "--", "shop", "web"]),
            (("proto", "expose", "shop", "web"),
             ["proto", "expose", "--no-input", "--origin=session", "--", "shop", "web"]),
            (("proto", "expose", "shop", "web", "--subdomain=-shop", "--port", "8080"),
             ["proto", "expose", "--no-input", "--origin=session", "--subdomain=-shop", "--port=8080", "--", "shop", "web"]),
            (("proto", "expose", "shop", "web", "--propose"), ["proto", "expose", "--propose", "--", "shop", "web"]),
            (("proto", "unexpose", "shop", "web"), ["proto", "unexpose", "--origin=session", "--", "shop", "web"]),
        )
        for arguments, relayed in cases:
            with self.subTest(arguments=arguments):
                self.cli_calls.unlink(missing_ok=True)
                result = self.nebula(*arguments)
                self.assertEqual(result.returncode, 0, result)
                self.assertEqual(self.cli_called(), [relayed])

    def test_has_the_cli_launch_the_compose_file_through_the_socket_of_docker_of_the_proto(self):
        # docker compose, run by nebula for the enclosure, meets the policy of the warden as in the enclosure itself.
        self.nebula("proto", "start", "shop")
        self.nebula("proto", "expose", "blog", "web", proto="blog")
        hosts = pathlib.Path(f"{self.cli_calls}.compose").read_text().splitlines()
        self.assertEqual(hosts, [f"unix://{self.socket('shop')}", f"unix://{self.socket('blog')}"])

    def test_gives_back_the_output_errors_and_status_of_the_cli(self):
        self.answer_with(stdout='{"name": "shop"}\n', stderr="nebula: a warning\n", status=0)
        result = self.nebula("proto", "show", "shop", "--json")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '{"name": "shop"}\n', "nebula: a warning\n"))
        self.answer_with(stderr="nebula: error: the compose file of shop is refused\n", status=5)
        result = self.nebula("proto", "start", "shop")
        self.assertEqual((result.returncode, result.stderr), (5, "nebula: error: the compose file of shop is refused\n"))

    def test_writes_each_action_of_the_session_in_activity_and_never_a_reading(self):
        self.nebula("proto", "show", "shop", "--json")
        self.nebula("proto", "expose", "shop", "web", "--propose")
        self.nebula("proto", "expose", "shop", "web", "--port", "80")
        self.nebula("proto", "restart", "shop", "web")
        self.answer_with(stderr="nebula: error: the compose file of shop is refused: it would give a container root\n",
                         status=5)
        self.nebula("proto", "start", "shop")
        self.assertEqual(self.activity_entries(), [
            ("expose", "shop", "web", "session", "succeeded", None),
            ("restart", "shop", "web", "session", "succeeded", None),
            # The message as the CLI prints it, without its prefix, as the Observatory keeps it.
            ("start", "shop", None, "session", "failed", "the compose file of shop is refused: it would give a container root"),
        ])

    def test_refuses_a_command_on_another_proto(self):
        for arguments in (("proto", "start", "blog"), ("proto", "show", "blog"), ("proto", "expose", "blog", "web"),
                          ("proto", "unexpose", "--", "blog", "web")):
            with self.subTest(arguments=arguments):
                message = self.assertCommandRefused(*arguments, says=["acts on shop alone", "blog"])
        self.assertIn("nebula proto unexpose blog web", message)
        self.assertEqual({entry[:5] for entry in self.activity_entries()},
                         {("nebula", "shop", None, "session", "failed")})

    def test_refuses_what_the_platform_alone_does_with_a_clear_message(self):
        for arguments, says in (
            (("guests", "write", "--expect", "none"), "the Guests are managed from the Observatory"),
            (("config", "show", "--global"), "the configuration of Claude"),
            (("config", "mcp", "set", "linear", "--proto", "shop", "--expect", "none"), "the configuration of Claude"),
            (("skill", "add", "mattpocock/skills", "--skill", "tdd", "--proto", "shop"), "Skills"),
            (("pulsar", "create", "shop", "nightly", "--shell", "true", "--schedule", "daily"), "the Pulsars"),
            (("pulsar", "pause-all"), "the Pulsars"),
            (("pulse", "list"), "the Pulsars"),
            (("proto", "delete", "shop", "--volumes"), "deleted from the Observatory"),
            (("proto", "create", "evil"), "the Nursery"),
            (("proto", "create", "--account", "acme", "evil"), "the Nursery"),
            (("proto", "accounts"), "the Nursery"),
            (("proto", "list", "--json"), "the Nursery"),
            (("proto", "logs", "shop", "web"), "docker compose logs"),
            (("proto", "migrate"), "the platform"),
            (("proto", "limit", "shop", "--memory", "64G"), "the ceiling of memory of a Proto is set from the Observatory"),
            (("proto", "env", "show", "shop", "--json"), "the variables of a Proto are managed from the Observatory"),
            (("proto", "env", "set", "shop", "API_KEY", "--expect", "none"), "the session reads and writes the .env"),
            (("session", "restart", "shop"), "the Claude sessions"),
            (("docker", "clean"), "docker compose down"),
            (("volume", "delete", "blog_data"), "docker compose down"),
            (("chart", "list", "shop", "--json"), "the Charts are managed from the Observatory alone"),
            (("chart", "write", "shop", "flow", "--expect", "none"), "reads and writes the files of .nebula/charts"),
            (("chart", "rename", "shop", "flow", "other", "--expect", "0" * 64), "the Charts are managed"),
            (("chart", "remove", "shop", "flow", "--expect", "0" * 64), "the Charts are managed"),
            (("activity", "record", "--action", "start"), "nebula offers nothing else here"),
            (("proto", "rename", "shop", "evil"), "nebula offers nothing else here"),
        ):
            with self.subTest(arguments=arguments):
                message = self.assertCommandRefused(*arguments, says=[says, "refused in the enclosure of shop",
                                                                      "proto show, start, stop, restart, expose, unexpose, "
                                                                      "privileged request"])
                self.assertIn(f"nebula {' '.join(arguments[:2])}", message)
        self.assertEqual(len(self.activity_entries()), 26)
        self.assertEqual({entry[:5] for entry in self.activity_entries()},
                         {("nebula", "shop", None, "session", "failed")})

    def test_refuses_the_github_connections(self):
        for arguments in CONNECTION_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, says=["refused in the enclosure of shop", CONNECTIONS_REFUSED])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "session", "failed")})

    def test_refuses_the_credentials_of_the_platform(self):
        for proto, says in (("shop", "the repository of shop alone"), ("shop+code-server", "the repository of shop alone")):
            with self.subTest(proto=proto):
                self.assertCommandRefused("github", "credential", "get", proto=proto, says=[says])

    def test_refuses_the_commands_of_the_base_of_the_server(self):
        for arguments in BASE_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, says=["refused in the enclosure of shop", BASE_REFUSED,
                                                            base_hint(arguments)])
        entries = self.activity_entries()
        self.assertEqual(len(entries), len(BASE_COMMANDS))
        self.assertEqual({entry[:5] for entry in entries}, {("nebula", "shop", None, "session", "failed")})
        self.assertIn(BASE_REFUSED, entries[0][5])

    def test_refuses_the_installation_of_a_repository(self):
        for arguments in (("proto", "install", "shop", "--accept"), ("proto", "install", "evil", "--plan", "--json"),
                          ("proto", "install", "evil", "--accept", "--retry", "session"), ("proto", "repositories", "--json")):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, says=["refused in the enclosure of shop",
                                                            "from the Observatory alone"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "session", "failed")})

    def test_refuses_the_blueprint_of_its_proto_with_a_clear_message(self):
        # A Blueprint the session writes cannot validate itself: it is exported from the Observatory alone.
        for arguments in (("proto", "blueprint", "show", "shop", "--json"),
                          ("proto", "blueprint", "export", "shop", "--expect", "none"),
                          ("proto", "blueprint", "declare", "shop", "API_KEY", "--expect", "none")):
            with self.subTest(arguments=arguments):
                message = self.assertCommandRefused(*arguments, says=[
                    "the Blueprint of a Proto is exported, and its variables declared, from the Observatory alone",
                    "the session reads and writes nebula.blueprint.yml of its folder itself",
                    "refused in the enclosure of shop"])
                self.assertIn("nebula proto blueprint", message)
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "session", "failed")})
        self.assertEqual(len(self.activity_entries()), 3)

    def test_relays_a_request_for_a_privileged_proto_and_writes_it_in_activity_with_its_reason(self):
        result = self.nebula("privileged", "request", "shop", "--reason", "it runs Docker in Docker")
        self.assertEqual(result.returncode, 0, result)
        self.nebula("privileged", "request", "--reason=-x", "--", "shop")
        self.assertEqual(self.cli_called(), [
            ["privileged", "request", "--origin=session", "--reason=it runs Docker in Docker", "--", "shop"],
            ["privileged", "request", "--origin=session", "--reason=-x", "--", "shop"],
        ])
        self.assertEqual(self.activity_entries()[0], ("privileged-request", "shop", None, "session", "succeeded", None))
        self.assertEqual(self.reasons(), ["it runs Docker in Docker", "-x"])

    def test_refuses_a_request_for_another_proto_and_what_the_owner_alone_decides(self):
        self.assertCommandRefused("privileged", "request", "blog", "--reason", "why", says=["acts on shop alone"])
        for arguments in (("privileged", "approve", "shop"), ("privileged", "grant", "shop"), ("privileged", "deny", "shop"),
                          ("privileged", "revoke", "blog"), ("privileged", "list")):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, says=["from the Observatory alone, with the password",
                                                            "privileged request"])
        self.assertEqual(self.nebula("privileged", "request", "shop").returncode, 2)
        # Activity keeps one line of 500 characters at most, as the CLI does.
        for reason in ("", "  ", "x" * 501, "two\nlines", "a\x1b[2Jb"):
            with self.subTest(reason=reason):
                result = self.nebula("privileged", "request", "shop", "--reason", reason)
                self.assertEqual(result.returncode, 2, result)
                self.assertIn("--reason", result.stderr)
        self.assertEqual(self.cli_called(), [])
        self.assertEqual(self.reasons(), [None] * len(self.activity_entries()))

    def test_knows_the_proto_by_its_socket(self):
        self.assertEqual(self.nebula("proto", "start", "blog", proto="blog").returncode, 0)
        self.assertEqual(self.cli_called(), [["proto", "start", "--origin=session", "--", "blog"]])
        self.cli_calls.unlink()
        self.assertCommandRefused("proto", "start", "shop", proto="blog", says=["acts on blog alone"])
        self.assertEqual(self.activity_entries()[0][:5], ("start", "blog", None, "session", "succeeded"))

    def test_passes_no_option_the_session_does_not_offer(self):
        for arguments in (("proto", "start", "shop", "--origin", "observatory"), ("proto", "expose", "shop", "web", "--ask"),
                          ("proto", "stop"), ("proto", "show", "shop", "extra"), ("proto", "show", "-shop"),
                          ("proto", "expose", "shop", "web", "--port", "http")):
            with self.subTest(arguments=arguments):
                result = self.nebula(*arguments)
                self.assertEqual(result.returncode, 2, result)
                self.assertIn("usage: nebula", result.stderr)
        self.assertEqual(self.cli_called(), [])
        self.assertEqual(self.activity_entries(), [])

    def test_explains_what_the_enclosure_offers(self):
        for arguments in ((), ("--help",), ("proto", "--help"), ("proto", "expose", "--help")):
            with self.subTest(arguments=arguments):
                result = self.nebula(*arguments)
                self.assertEqual(result.returncode, 0 if arguments else 2, result)
                self.assertIn("usage: nebula", result.stdout + result.stderr)
        result = self.nebula("--help")
        self.assertIn("in the enclosure of shop", result.stdout)
        self.assertIn("expose", result.stdout)
        self.assertNotIn("guests", result.stdout)
        self.assertEqual(self.cli_called(), [])

    def answer_token(self, token="ghs_shop_1", minutes=60, repository="my-protos/shop"):
        expires = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + minutes * 60))
        self.answer_with(stdout=json.dumps({"token": token, "expires_at": expires, "repository": repository}) + "\n")

    def write_links(self, **repositories):
        """The links of the Protos, as nebula writes them: the numeric id of the repository of each."""
        (self.root / "links.json").write_text(json.dumps({"links": {
            proto: {"connection": "organization", "repository_id": number} for proto, number in repositories.items()}}))

    def test_forgets_a_token_at_once_when_the_link_of_the_proto_changes(self):
        self.write_links(shop=1, blog=2)
        self.answer_token()
        self.assertEqual(self.nebula("github", "token").stdout, "ghs_shop_1\n")
        # The link of another Proto changes nothing.
        self.write_links(shop=1, blog=3)
        self.answer_token("ghs_shop_2")
        self.assertEqual(self.nebula("github", "token").stdout, "ghs_shop_1\n")
        self.write_links(shop=4, blog=3)
        self.assertEqual(self.nebula("github", "token").stdout, "ghs_shop_2\n")
        # Without its link, nothing kept is given: the CLI says why.
        self.write_links(blog=3)
        self.answer_with(status=1, stderr="nebula: error: shop is linked to no repository on GitHub\n")
        result = self.nebula("github", "token")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("shop is linked to no repository", result.stderr)

    def test_forgets_a_token_at_once_when_the_connection_or_the_access_of_the_proto_changes(self):
        number = "aaaaaaaaaaaa"
        entry = {"account": "acme", "state": "active", "permissions": {"contents": "write"}, "read_at": "1"}

        def write(connection, access=None):
            (self.root / "links.json").write_text(json.dumps({
                "links": {"shop": {"connection": number, "repository_id": 1}},
                "access": {"shop": {"repository": "acme/shop", **(access or {})}}}))
            (self.root / "connections.json").write_text(json.dumps({
                "connections": {number: connection, "bbbbbbbbbbbb": {"read_at": "2"}}, "requests": {}}))

        def asked():
            before = len(self.cli_called()) if self.cli_calls.exists() else 0
            self.assertEqual(self.nebula("github", "token").returncode, 0)
            return len(self.cli_called()) - before

        self.answer_token()
        write(entry)
        self.assertEqual(asked(), 1)
        # Read again, or a GitHub that does not answer: the same token, without asking GitHub.
        for same in ({**entry, "read_at": "2"}, {**entry, "read_error": "GitHub does not answer"}):
            write(same)
            self.assertEqual(asked(), 0)
        write(entry, {"repository": "acme/store"})
        self.assertEqual(asked(), 0)
        for changed in ({**entry, "permissions": {"contents": "read"}}, {**entry, "state": "suspended"},
                        {**entry, "app_id": 778}):
            with self.subTest(changed=changed):
                write(changed)
                self.assertEqual((asked(), asked()), (1, 0))
        write(entry, {"cause": "repository"})
        self.assertEqual(asked(), 1)
        write(entry)
        self.assertEqual(asked(), 1)
        # Unreadable: nothing kept is given.
        (self.root / "connections.json").write_text("{")
        self.assertEqual((asked(), asked()), (1, 1))

    def test_gives_the_session_the_token_of_the_repository_of_its_proto(self):
        self.answer_token()
        result = self.nebula("github", "token")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "ghs_shop_1\n", ""))
        # The CLI asks the GitHub App for the repository of the Proto of the socket, never of what is asked (ADR 0028).
        self.assertEqual(self.cli_called(), [["github", "token", "--json", "--", "shop"]])
        # A token is a reading: never in Activity.
        self.assertEqual(self.activity_entries(), [])

    def test_knows_the_repository_by_the_socket(self):
        self.answer_token("ghs_blog_1", repository="my-protos/blog")
        self.assertEqual(self.nebula("github", "token", proto="blog").stdout, "ghs_blog_1\n")
        self.assertEqual(self.cli_called(), [["github", "token", "--json", "--", "blog"]])

    def test_keeps_a_token_until_shortly_before_it_ends(self):
        self.write_links(shop=1, blog=2)
        self.answer_token(minutes=60)
        for _ in range(3):
            self.assertEqual(self.nebula("github", "token").stdout, "ghs_shop_1\n")
        self.assertEqual(len(self.cli_called()), 1)
        # Each Proto its own: blog never gets the token of shop.
        self.answer_token("ghs_blog_1", repository="my-protos/blog")
        self.assertEqual(self.nebula("github", "token", proto="blog").stdout, "ghs_blog_1\n")
        self.assertEqual(len(self.cli_called()), 2)

    def test_asks_again_for_a_token_that_ends_within_minutes(self):
        self.answer_token(minutes=5)
        self.nebula("github", "token")
        self.answer_token("ghs_shop_2", minutes=60)
        self.assertEqual(self.nebula("github", "token").stdout, "ghs_shop_2\n")
        self.assertEqual(len(self.cli_called()), 2)

    def test_gives_back_why_there_is_no_token(self):
        self.answer_with(stderr="nebula: error: the GitHub App reaches no repository my-protos/shop\n", status=1)
        for _ in range(2):
            result = self.nebula("github", "token")
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn("reaches no repository my-protos/shop", result.stderr)
        self.assertEqual(len(self.cli_called()), 2)
        self.answer_with(stdout="not json\n")
        result = self.nebula("github", "token")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read the token of shop", result.stderr)

    def test_refuses_a_token_of_another_proto_and_the_rest_of_github(self):
        for arguments in (("github", "token", "blog"), ("github", "token", "shop"), ("github", "repo", "delete"),
                          ("github",)):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, says=["the token of the repository of shop alone",
                                                            "nebula github token"])
        result = self.nebula("github", "token", "--json")
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(self.cli_called(), [])

    def test_stops_a_command_that_runs_too_long(self):
        self.answer_with(sleep=10)
        started = time.monotonic()
        result = self.nebula("proto", "start", "shop")
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual(result.returncode, 1)
        self.assertIn("took longer than 3 seconds", result.stderr)
        self.assertEqual(self.activity_entries()[0][:5], ("start", "shop", None, "session", "failed"))

    def test_answers_a_request_it_cannot_read_with_an_error(self):
        for request in (b"not json\n", b'{"arguments": "proto"}\n', b'{"arguments": [1]}\n', b"x" * 70000 + b"\n"):
            with self.subTest(request=request[:20]):
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.connect(str(self.commands_socket("shop")))
                    client.sendall(request)
                    client.shutdown(socket.SHUT_WR)
                    answer = json.loads(client.makefile("rb").readline())
                self.assertEqual(answer["status"], 2)
                self.assertIn("cannot read the request", answer["stderr"])
        self.assertEqual(self.cli_called(), [])

    def test_drops_a_caller_that_never_sends_its_request(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(self.commands_socket("shop")))
            client.settimeout(15)
            started = time.monotonic()
            answer = json.loads(client.makefile("rb").readline())
            self.assertLess(time.monotonic() - started, 12)
        self.assertEqual(answer["status"], 2)
        self.assertIn("cannot read the request", answer["stderr"])
        self.assertEqual(self.nebula("proto", "show", "shop").returncode, 0)

    def test_says_so_when_the_warden_does_not_answer(self):
        self.stop_warden()
        result = self.nebula("proto", "show", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the warden does not answer", result.stderr)

    def test_opens_the_socket_of_commands_to_the_root_of_the_containers(self):
        self.assertEqual(oct(self.commands_socket("shop").stat().st_mode & 0o777), "0o666")
        (self.protos_dir / "late").mkdir()
        self.wait_for(lambda: self.commands_socket("late").exists(), "the socket of commands of late")
        shutil.rmtree(self.protos_dir / "late")
        self.wait_for(lambda: not (self.sockets_dir / "late").exists(), "the end of the sockets of late")


class CodeServerCommands(CommandsTest):
    """The socket of commands of the code-server of a Proto: the rights of its session, with the origin code-server."""

    def test_relays_what_the_session_may_ask_with_the_origin_code_server(self):
        cases = (
            (("proto", "show", "shop", "--json"), ["proto", "show", "--json", "--", "shop"]),
            (("proto", "start", "shop"), ["proto", "start", "--origin=code-server", "--", "shop"]),
            (("proto", "stop", "shop"), ["proto", "stop", "--", "shop"]),
            (("proto", "expose", "shop", "web"),
             ["proto", "expose", "--no-input", "--origin=code-server", "--", "shop", "web"]),
            (("privileged", "request", "shop", "--reason", "it runs Docker in Docker"),
             ["privileged", "request", "--origin=code-server", "--reason=it runs Docker in Docker", "--", "shop"]),
        )
        for arguments, relayed in cases:
            with self.subTest(arguments=arguments):
                self.cli_calls.unlink(missing_ok=True)
                result = self.nebula(*arguments, proto="shop+code-server")
                self.assertEqual(result.returncode, 0, result)
                self.assertEqual(self.cli_called(), [relayed])
        # docker compose, run by nebula, goes through the socket of Docker of the Proto, as for its session.
        hosts = set(pathlib.Path(f"{self.cli_calls}.compose").read_text().splitlines())
        self.assertEqual(hosts, {f"unix://{self.socket('shop')}"})
        self.assertEqual([entry[:5] for entry in self.activity_entries()], [
            ("start", "shop", None, "code-server", "succeeded"),
            ("stop", "shop", None, "code-server", "succeeded"),
            ("expose", "shop", "web", "code-server", "succeeded"),
            ("privileged-request", "shop", None, "code-server", "succeeded"),
        ])

    def test_refuses_another_proto_and_what_the_platform_alone_does(self):
        self.assertCommandRefused("proto", "start", "blog", proto="shop+code-server", says=["acts on shop alone"])
        self.assertCommandRefused("guests", "list", proto="shop+code-server", says=["the Guests"])
        self.assertCommandRefused("proto", "delete", "shop", proto="shop+code-server")
        self.assertCommandRefused("proto", "accounts", proto="shop+code-server", says=["the Nursery"])
        self.assertCommandRefused("proto", "create", "--account=acme", "evil", proto="shop+code-server", says=["the Nursery"])
        self.assertCommandRefused("proto", "env", "generate", "shop", "SECRET", "--expect", "none",
                                  proto="shop+code-server", says=["the variables of a Proto"])
        self.assertCommandRefused("chart", "show", "shop", "flow", proto="shop+code-server",
                                  says=["the Charts are managed from the Observatory alone"])
        self.assertCommandRefused("chart", "remove", "shop", "flow", "--expect", "0" * 64, proto="shop+code-server",
                                  says=["the Charts are managed from the Observatory alone"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()},
                         {("nebula", "shop", None, "code-server", "failed")})

    def test_refuses_the_github_connections(self):
        for arguments in CONNECTION_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop+code-server", says=[CONNECTIONS_REFUSED])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "code-server", "failed")})

    def test_refuses_the_commands_of_the_base_of_the_server(self):
        for arguments in BASE_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop+code-server", says=[BASE_REFUSED])
        entries = self.activity_entries()
        self.assertEqual(len(entries), len(BASE_COMMANDS))
        self.assertEqual({entry[:5] for entry in entries}, {("nebula", "shop", None, "code-server", "failed")})

    def test_refuses_the_installation_of_a_repository(self):
        for arguments in (("proto", "install", "shop", "--accept"), ("proto", "install", "evil", "--plan", "--json"),
                          ("proto", "install", "evil", "--accept", "--retry", "session"), ("proto", "repositories", "--json")):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop+code-server", says=["from the Observatory alone"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()},
                         {("nebula", "shop", None, "code-server", "failed")})

    def test_refuses_the_blueprint_of_its_proto(self):
        self.assertCommandRefused("proto", "blueprint", "export", "shop", "--expect", "none", proto="shop+code-server",
                                  says=["the Blueprint of a Proto is exported, and its variables declared, from the Observatory alone"])
        self.assertEqual([entry[:5] for entry in self.activity_entries()],
                         [("nebula", "shop", None, "code-server", "failed")])

    def test_gives_the_token_of_the_repository_of_its_proto(self):
        self.answer_with(stdout=json.dumps({"token": "ghs_shop_1", "repository": "my-protos/shop",
                                            "expires_at": "2099-01-01T00:00:00+00:00"}))
        result = self.nebula("github", "token", proto="shop+code-server")
        self.assertEqual((result.returncode, result.stdout), (0, "ghs_shop_1\n"))
        self.assertEqual(self.cli_called(), [["github", "token", "--json", "--", "shop"]])


class NurseryCommands(CommandsTest):
    """The socket of commands of the Nursery: it creates and lists the Protos, and sees nothing of them."""

    def setUp(self):
        super().setUp()
        self.wait_for(lambda: self.commands_socket("nursery").exists(), "the socket of commands of the Nursery")

    def nursery(self, *arguments):
        return self.nebula(*arguments, proto="nursery")

    def assertNurseryRefused(self, *arguments, says=()):
        return self.assertCommandRefused(*arguments, proto="nursery",
                                         says=["refused in the Nursery", "proto create, proto list, proto accounts and privileged request",
                                               *says])

    def test_relays_the_creation_and_the_list_of_the_protos_to_the_cli(self):
        cases = (
            (("proto", "create", "notes"), ["proto", "create", "--", "notes"]),
            (("proto", "create", "--local", "notes"), ["proto", "create", "--local", "--", "notes"]),
            (("proto", "create", "--", "notes"), ["proto", "create", "--", "notes"]),
            (("proto", "create", "--account", "acme", "notes"),
             ["proto", "create", "--account=acme", "--origin=nursery", "--", "notes"]),
            (("proto", "create", "notes", "--account=acme"),
             ["proto", "create", "--account=acme", "--origin=nursery", "--", "notes"]),
            (("proto", "accounts"), ["proto", "accounts"]),
            (("proto", "list",), ["proto", "list"]),
            # Without the repositories of the Protos: the Nursery sees into none.
            (("proto", "list", "--json"), ["proto", "list", "--json", "--without-github"]),
        )
        for arguments, relayed in cases:
            with self.subTest(arguments=arguments):
                self.cli_calls.unlink(missing_ok=True)
                result = self.nursery(*arguments)
                self.assertEqual(result.returncode, 0, result)
                self.assertEqual(self.cli_called(), [relayed])

    def test_gives_the_cli_no_docker_of_a_proto(self):
        self.nursery("proto", "create", "notes")
        self.nursery("proto", "list", "--json")
        self.assertEqual(pathlib.Path(f"{self.cli_calls}.compose").read_text().splitlines(), ["", ""])

    def test_writes_each_creation_in_activity_on_its_proto_and_never_the_list(self):
        self.nursery("proto", "list")
        self.nursery("proto", "create", "notes")
        self.answer_with(stderr="nebula: error: the repository my-protos/blog already exists on GitHub\n", status=1)
        result = self.nursery("proto", "create", "blog")
        self.assertEqual(result.returncode, 1)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(self.activity_entries(), [
            ("create", "notes", None, "nursery", "succeeded", None),
            ("create", "blog", None, "nursery", "failed", "the repository my-protos/blog already exists on GitHub"),
        ])

    def test_gives_the_names_of_the_accounts_a_proto_can_be_created_in_and_notes_nothing(self):
        self.answer_with(stdout="my-protos\nacme\n")
        result = self.nursery("proto", "accounts")
        self.assertEqual((result.returncode, result.stdout), (0, "my-protos\nacme\n"))
        self.assertEqual(self.activity_entries(), [])

    def test_relays_no_account_that_is_not_the_name_of_one(self):
        for account in ("--local", "-x", "a/b", "../x", "a b", "a;b", "", "x" * 101):
            with self.subTest(account=account):
                result = self.nursery("proto", "create", f"--account={account}", "notes")
                self.assertEqual(result.returncode, 2, result)
                self.assertIn("is not the name of an account", result.stderr)
        for arguments in (("proto", "create", "--account=acme", "--local", "notes"), ("proto", "accounts", "--json"),
                          ("proto", "accounts", "acme"), ("proto", "create", "--account=acme", "--json", "notes")):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.nursery(*arguments).returncode, 2)
        self.assertEqual(self.cli_called(), [])

    def test_leaves_the_names_to_the_cli(self):
        # After "--", even "-x" is a name, which the CLI refuses as any invalid one.
        self.answer_with(stderr="nebula: error: invalid name '-x'\n", status=1)
        self.assertEqual(self.nursery("proto", "create", "--", "-x").returncode, 1)
        self.assertEqual(self.cli_called(), [["proto", "create", "--", "-x"]])

    def test_refuses_whatever_would_see_or_change_a_proto(self):
        for arguments, says in (
            (("proto", "show", "shop"), "creates and lists the Protos, and never sees into one"),
            (("proto", "start", "shop"), "creates and lists the Protos, and never sees into one"),
            (("proto", "expose", "shop", "web"), "creates and lists the Protos, and never sees into one"),
            (("proto", "logs", "shop", "web"), "creates and lists the Protos, and never sees into one"),
            (("proto", "delete", "shop"), "deleted from the Observatory"),
            (("proto", "migrate"), "the platform"),
            (("proto", "env", "reveal", "shop", "API_KEY"), "the variables of a Proto are managed from the Observatory alone"),
            (("github", "token"), "the Nursery has no repository"),
            (("github", "token", "shop"), "the Nursery has no repository"),
            (("guests", "write", "--expect", "none"), "the Guests are managed from the Observatory"),
            (("config", "show", "--global"), "the configuration of Claude"),
            (("skill", "list"), "Skills"),
            (("pulsar", "create", "shop", "nightly", "--shell", "true", "--schedule", "daily"), "the Pulsars"),
            (("session", "restart", "shop"), "the Claude sessions"),
            (("docker", "clean"), "the Observatory"),
            (("volume", "list"), "the Observatory"),
            (("chart", "list", "shop"), "the Charts are managed from the Observatory alone"),
            (("chart", "rename", "shop", "flow", "other", "--expect", "0" * 64), "the Charts are managed"),
            (("chart", "remove", "shop", "flow", "--expect", "0" * 64), "the Charts are managed"),
            (("activity", "record"), "nebula offers nothing else here"),
        ):
            with self.subTest(arguments=arguments):
                message = self.assertNurseryRefused(*arguments, says=[says])
                self.assertIn(f"nebula {' '.join(arguments[:2])}", message)
        self.assertEqual(len(self.activity_entries()), 20)
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", None, None, "nursery", "failed")})

    def test_refuses_the_github_connections(self):
        for arguments in CONNECTION_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=[CONNECTIONS_REFUSED])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", None, None, "nursery", "failed")})

    def test_refuses_the_commands_of_the_base_of_the_server(self):
        for arguments in BASE_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=[BASE_REFUSED, base_hint(arguments)])
        entries = self.activity_entries()
        self.assertEqual(len(entries), len(BASE_COMMANDS))
        self.assertEqual({entry[:5] for entry in entries}, {("nebula", None, None, "nursery", "failed")})

    def test_refuses_the_installation_of_a_repository(self):
        for arguments in (("proto", "install", "shop", "--accept"), ("proto", "install", "evil", "--plan", "--json"),
                          ("proto", "install", "evil", "--accept", "--retry", "session"), ("proto", "repositories", "--json")):
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=["from the Observatory alone"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", None, None, "nursery", "failed")})

    def test_refuses_the_blueprint_of_a_proto(self):
        for arguments in (("proto", "blueprint", "show", "shop"), ("proto", "blueprint", "export", "shop", "--expect", "none"),
                          ("proto", "blueprint", "declare", "shop", "--from-env", "--expect", "none")):
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=["the Blueprint of a Proto is exported, and its variables "
                                                            "declared, from the Observatory alone"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", None, None, "nursery", "failed")})
        self.assertEqual(len(self.activity_entries()), 3)

    def test_explains_where_the_variables_of_a_proto_are_managed(self):
        for arguments in (("proto", "env", "show", "shop"), ("proto", "env", "set", "shop", "API_KEY", "--expect", "none")):
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=["the variables of a Proto are managed from the Observatory alone"])

    def test_relays_a_request_for_a_privileged_proto_on_the_proto_it_names(self):
        result = self.nursery("privileged", "request", "blog", "--reason", "the network of the server")
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(self.cli_called(),
                         [["privileged", "request", "--origin=nursery", "--reason=the network of the server", "--", "blog"]])
        self.assertEqual(self.activity_entries(), [("privileged-request", "blog", None, "nursery", "succeeded", None)])
        self.assertEqual(self.reasons(), ["the network of the server"])
        self.cli_calls.unlink()
        for arguments in (("privileged", "approve", "blog"), ("privileged", "grant", "blog"), ("privileged", "list")):
            with self.subTest(arguments=arguments):
                self.assertNurseryRefused(*arguments, says=["from the Observatory alone, with the password"])

    def test_passes_no_option_the_nursery_does_not_offer(self):
        for arguments in (("proto", "create"), ("proto", "create", "a", "b"), ("proto", "list", "extra"),
                          ("proto", "create", "notes", "--origin", "session"), ("proto", "list", "--all")):
            with self.subTest(arguments=arguments):
                result = self.nursery(*arguments)
                self.assertEqual(result.returncode, 2, result)
                self.assertIn("usage: nebula", result.stderr)
        self.assertEqual(self.cli_called(), [])
        self.assertEqual(self.activity_entries(), [])

    def test_explains_what_the_nursery_offers(self):
        result = self.nursery("--help")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("in the Nursery", result.stdout)
        self.assertIn("create", result.stdout)
        self.assertNotIn("expose", result.stdout)
        self.assertEqual(self.cli_called(), [])

    def test_the_sockets_of_a_proto_still_refuse_its_creation_and_the_list(self):
        self.assertCommandRefused("proto", "create", "evil", says=["refused in the enclosure of shop", "the Nursery"])
        self.assertCommandRefused("proto", "list", says=["refused in the enclosure of shop"])


def compose_installed():
    try:
        return subprocess.run(["docker", "compose", "version"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@unittest.skipUnless(compose_installed(), "needs the docker CLI and its compose plugin")
class PulseCommands(CommandsTest):
    """The socket of commands of a Pulse: it asks nothing of the platform, the token of its repository included."""

    def setUp(self):
        super().setUp()
        (self.clones_dir / "shop.nightly").mkdir(parents=True)
        self.wait_for(lambda: self.commands_socket("shop.nightly").exists(), "the socket of commands of the Pulse")

    def test_refuses_everything_a_pulse_asks_and_writes_it_in_activity_on_its_proto(self):
        for arguments in (("github", "token"), ("proto", "show", "shop"), ("proto", "expose", "shop", "web"),
                          ("privileged", "request", "shop", "--reason", "Docker in Docker"), ("pulsar", "list"),
                          ("proto", "create", "notes"), ("proto", "accounts"), ("proto", "env", "show", "shop"),
                          ("chart", "write", "shop", "flow", "--expect", "none"),
                          ("chart", "rename", "shop", "flow", "other", "--expect", "0" * 64),
                          ("chart", "remove", "shop", "flow", "--expect", "0" * 64)):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop.nightly",
                                          says=["refused in the Pulse shop.nightly", "runner of Nebula alone"])
        entries = self.activity_entries()
        self.assertEqual(len(entries), 11)
        self.assertEqual({entry[:5] for entry in entries}, {("nebula", "shop", None, "pulse", "failed")})

    def test_refuses_the_github_connections(self):
        for arguments in CONNECTION_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop.nightly", says=["refused in the Pulse shop.nightly"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "pulse", "failed")})

    def test_refuses_the_commands_of_the_base_of_the_server(self):
        for arguments in BASE_COMMANDS:
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop.nightly",
                                          says=["refused in the Pulse shop.nightly", BASE_REFUSED])
        entries = self.activity_entries()
        self.assertEqual(len(entries), len(BASE_COMMANDS))
        self.assertEqual({entry[:5] for entry in entries}, {("nebula", "shop", None, "pulse", "failed")})

    def test_refuses_the_installation_of_a_repository(self):
        for arguments in (("proto", "install", "shop", "--accept"), ("proto", "install", "evil", "--plan", "--json"),
                          ("proto", "install", "evil", "--accept", "--retry", "session"), ("proto", "repositories", "--json")):
            with self.subTest(arguments=arguments):
                self.assertCommandRefused(*arguments, proto="shop.nightly", says=["refused in the Pulse shop.nightly"])
        self.assertEqual({entry[:5] for entry in self.activity_entries()}, {("nebula", "shop", None, "pulse", "failed")})

    def test_refuses_the_blueprint_of_its_proto(self):
        self.assertCommandRefused("proto", "blueprint", "export", "shop", "--expect", "none", proto="shop.nightly",
                                  says=["refused in the Pulse shop.nightly", "runner of Nebula alone"])
        self.assertEqual([entry[:5] for entry in self.activity_entries()], [("nebula", "shop", None, "pulse", "failed")])

    def test_explains_why_without_writing_activity(self):
        result = self.nebula("--help", proto="shop.nightly")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("asks nothing of the platform", result.stdout)
        self.assertEqual(self.activity_entries(), [])


class ComposeThroughTheWarden(WardenTest):
    """docker compose itself, pointed at the socket of shop, as in the enclosure of the Proto."""

    def setUp(self):
        super().setUp()
        self.docker.add_image("busybox:1.37")
        self.shop = self.protos_dir / "shop"

    def compose(self, *arguments):
        return subprocess.run(["docker", "compose", *arguments], cwd=self.shop, capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL, env={**os.environ, "DOCKER_HOST": f"unix://{self.socket('shop')}"})

    def test_up_ps_logs_exec_and_down_work_as_usual(self):
        (self.shop / "compose.yaml").write_text(textwrap.dedent("""\
            services:
              web:
                image: busybox:1.37
                user: root
                ports: ["8080:80"]
                volumes: [./data:/data, cache:/cache]
            volumes:
              cache: {}
        """))
        for arguments, says in ((("up", "-d"), "Started"), (("ps",), "shop-web-1"), (("logs", "web"), "hello"),
                                (("exec", "-T", "web", "true"), ""), (("down", "-v"), "Removed")):
            with self.subTest(arguments=arguments):
                result = self.compose(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(says, result.stdout + result.stderr)
        self.assertEqual(self.activity_entries(), [])
        self.assertEqual((self.docker.containers, self.docker.volumes), ({}, {}))

    def test_up_prints_the_refusal_of_a_privileged_compose_file(self):
        (self.shop / "compose.yaml").write_text(textwrap.dedent("""\
            services:
              web:
                image: busybox:1.37
                privileged: true
                volumes: [/run/docker.sock:/var/run/docker.sock]
        """))
        result = self.compose("up", "-d")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("web: privileged: gives the container root on the server; remove it", result.stderr)
        self.assertIn("web: volumes: /run/docker.sock: mounts /run/docker.sock, the socket of Docker", result.stderr)
        self.assertIn("Privileged Proto", result.stderr)
        self.assertEqual(self.docker.received("POST", "/containers/create"), [])
        [entry] = self.activity_entries()
        self.assertEqual(entry[:5], ("docker", "shop", "web", "docker", "failed"))
