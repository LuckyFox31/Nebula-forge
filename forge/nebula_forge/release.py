#!/usr/bin/env python3
"""nebula-bootstrap: downloads a published version of Nebula, checks its attestation, unpacks it and opens the Forge.

    sudo python3 -c "$(curl -fsSL https://github.com/LuckyFox31/Nebula-forge/releases/latest/download/nebula-bootstrap.py)"
                                 install the latest stable version of Nebula
    sudo python3 -c "$(curl -fsSL https://github.com/LuckyFox31/Nebula-forge/releases/latest/download/nebula-bootstrap.py)" --release 1.2.0-rc.1
                                 install that version, a pre-version included: a pre-version is never chosen
                                 unless asked for by its number

The line pasted in an SSH session of a fresh server (ADR 0038). Each tag v1.x.y (or v1.x.y-rc.n) of the repository
publishes, by its workflow .github/workflows/release.yml, the archive nebula-<version>.tar.gz, the bundle of its
attestation of provenance, nebula-<version>.tar.gz.sigstore.json, and this file, nebula-bootstrap.py (ADR 0040).

Before running anything of the archive, the bootstrap checks its attestation with gh attestation verify, with the
bundle published beside it and Sigstore's public trusted root: no identity on GitHub is needed, neither of root nor of
dev. The attestation must prove that the archive was built from LuckyFox31/Nebula-forge, at the tag of the version,
by its release workflow, on a runner hosted by GitHub. Otherwise nothing is unpacked nor run. gh itself is a pinned
version, downloaded from the releases of the GitHub CLI and checked against its SHA-256 written below, into a
temporary folder removed at the end.

Then the archive is unpacked into the folder of the platform, /opt/nebula-forge/release, its version is printed, and
the Forge opens: forge/bin/nebula-forge install, from the archive.

Pasted again on a server where the Forge left an installation, the line replaces nothing before the Forge has read
its state: an installation in progress opens the Forge of the release already unpacked, which takes it up where it
stopped (or comes back to its session); an installation done is refused, with sudo nebula update to apply a new version.

The same module serves sudo nebula update (list_releases, choose_update, fetch_verified, unpack): an archive is
checked the same way whoever downloads it, and the version proposed is chosen by one rule.

Exit codes: 0 never here (the Forge replaces the process); 1 on any error, nothing run; 130 when interrupted.

For the tests, environment variables replace the addresses and paths: NEBULA_FORGE_GITHUB_API (the API of GitHub),
NEBULA_FORGE_GH (a gh to use instead of the pinned one), NEBULA_FORGE_GH_DOWNLOAD (the releases of the GitHub CLI),
NEBULA_FORGE_RELEASE_DIR (the folder of the platform), NEBULA_FORGE_STATE and NEBULA_FORGE_CONFIG (the state and the
configuration of the Forge). Plain http is accepted for the loopback address alone. They are read by test_variable()
alone, which ignores them when the process is really root (as paths.py of the package does): sudo -E, an env_keep or
root in SSH never chooses the gh that checks the attestation, nor where the releases come from.

Only the Python standard library is used.
"""

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request

# The repository whose tags are the versions of Nebula, and the workflow that publishes them (ADR 0040).
REPOSITORY = "LuckyFox31/Nebula-forge"
RELEASE_WORKFLOW = ".github/workflows/release.yml"
GITHUB_API = "https://api.github.com"

# The folder of the platform: the archive of the installed version, unpacked (root:root, readable by all).
RELEASE_DIR = "/opt/nebula-forge/release"
# The entry point of the Forge, in the archive.
FORGE_ENTRY = "forge/bin/nebula-forge"
# What the Forge leaves of an installation (paths.py and state.py of the package, which this file does not import):
# a server where an installation is in progress, or done, keeps its release until the Forge has read its state.
STATE_FILE = "/var/lib/nebula-forge/state.json"
CONFIG_FILE = "/etc/nebula/forge/config.json"
INSTALL_ENTRY = "install"

# One version for the whole of Nebula: 1.x.y, or a pre-version 1.x.y-rc.n (ADR 0040).
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.(0|[1-9][0-9]*))?")

# The GitHub CLI that checks the attestation, pinned with the SHA-256 of its archives, from gh_<version>_checksums.txt
# of its release. A gh from 2.49.0 on verifies a bundle without being logged in (--bundle disables its check of the
# login: cmdutil.DisableAuthCheckFlag in pkg/cmd/attestation/verify/verify.go). Bump the three together.
GH_VERSION = "2.103.3"
GH_SHA256 = {
    "amd64": "4c806978ffce1cec70853302a56d70ac6da4f19bae7adca4e1a8ab00633dd91d",
    "arm64": "ee32df2323c8847f5fac6cb6b4b69ca75828e9329a8f22f677021f7b3306ce63",
}
GH_DOWNLOAD = "https://github.com/cli/cli/releases/download"
MACHINES = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}

# The folder an archive given by hand holds (sudo nebula update --from), and the staging folder of unpack(), next to
# the release.
TOP_FOLDER = re.compile(r"nebula-[A-Za-z0-9][A-Za-z0-9._+-]*")
STAGING_PREFIX = ".release-"
# The SHA-256 of the archive the release came from, in the release: the same archive is not unpacked twice.
ARCHIVE_MARK = ".nebula-forge-archive"
# What updating to a major version asks of the owner, in the archive of each version (ADR 0040): a section
# "## <major>" each, shown before sudo nebula update crosses into that major.
UPGRADING = "UPGRADING.md"
# The releases listed by page, and the pages read at most: a hundred versions each.
RELEASES_PER_PAGE = 100
RELEASES_PAGES = 10

# Beyond, a download is refused: the archive weighs a few MiB, gh a dozen.
DOWNLOAD_LIMIT = 256 * 1024 * 1024
TIMEOUT = 60
VERIFY_TIMEOUT = 300

# What gh keeps of the environment: never a token of GitHub, which the check needs not and which root has not.
KEPT_VARIABLES = ("PATH", "LANG", "LC_ALL", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy",
                  "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")


class ReleaseError(Exception):
    """A version that cannot be downloaded, checked or unpacked: nothing of it is run."""


def really_root():
    """Whether the process is really root, by its effective uid: never from the environment."""
    return os.geteuid() == 0


def running_as_root():
    """Whether the bootstrap may install: root. Its own function, so that the tests run it as root unprivileged."""
    return os.geteuid() == 0


def test_variable(variable, default=None):
    """The value of a variable of the tests (NEBULA_FORGE_*, NEBULA_VERSION_FILE), or default: always default when the
    process is really root, whatever its environment holds. The one reader of these variables, for the bootstrap and
    for the package (paths.test_variable)."""
    if really_root():
        return default
    return os.environ.get(variable) or default


def parse_version(text):
    """The version given, without its v; ReleaseError when it is not 1.x.y or 1.x.y-rc.n."""
    version = text[1:] if text.startswith("v") else text
    if not VERSION_PATTERN.fullmatch(version):
        raise ReleaseError(f"{text!r} is not a version of Nebula: give it as 1.2.3, or 1.2.3-rc.1 for a pre-version")
    return version


def is_prerelease(version):
    return "-" in version


def tag_of(version):
    return f"v{version}"


def archive_name(version):
    return f"nebula-{version}.tar.gz"


def bundle_name(version):
    """The bundle of the attestation of the archive, published beside it."""
    return f"{archive_name(version)}.sigstore.json"


def check_address(url):
    """HTTPS only, plain http for the loopback address alone (the tests)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https":
        return
    if parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1"):
        return
    raise ReleaseError(f"refused to download {url}: HTTPS only")


def request(url, accept):
    check_address(url)
    return urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "nebula-forge"})


def fetch_json(url):
    try:
        with urllib.request.urlopen(request(url, "application/vnd.github+json"), timeout=TIMEOUT) as response:
            return json.loads(response.read(DOWNLOAD_LIMIT))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise ReleaseError(f"GitHub answered {error.code} to {url}") from None
    except (urllib.error.URLError, OSError) as error:
        raise ReleaseError(f"cannot reach {url}: {getattr(error, 'reason', error)}") from None
    except ValueError:
        raise ReleaseError(f"GitHub did not answer JSON to {url}") from None


def download(url, path, limit=DOWNLOAD_LIMIT):
    """Downloads url into path, refused beyond limit bytes."""
    try:
        with urllib.request.urlopen(request(url, "application/octet-stream"), timeout=TIMEOUT) as response, \
                open(path, "wb") as output:
            size = 0
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ReleaseError(f"{url} is larger than {limit} bytes: refused")
                output.write(chunk)
    except urllib.error.HTTPError as error:
        raise ReleaseError(f"GitHub answered {error.code} to {url}") from None
    except (urllib.error.URLError, OSError) as error:
        raise ReleaseError(f"cannot download {url}: {getattr(error, 'reason', error)}") from None


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def find_release(version=None, api=None, repository=REPOSITORY):
    """The release of version, or the latest stable one: {"version", "prerelease", "archive", "bundle"}, the last two
    the addresses of their downloads. GitHub never gives a pre-version as the latest; it is refused here too."""
    api = (api or test_variable("NEBULA_FORGE_GITHUB_API", GITHUB_API)).rstrip("/")
    if version is None:
        release = fetch_json(f"{api}/repos/{repository}/releases/latest")
        if release is None:
            raise ReleaseError(f"{repository} has no stable version published yet: give the number of a pre-version")
    else:
        release = fetch_json(f"{api}/repos/{repository}/releases/tags/{tag_of(version)}")
        if release is None:
            raise ReleaseError(f"{repository} has no published version {version}")
    if not isinstance(release, dict) or not isinstance(release.get("tag_name"), str):
        raise ReleaseError(f"GitHub gave no tag for the release of {repository}")
    found = parse_version(release["tag_name"])
    if not release["tag_name"].startswith("v") or (version is not None and found != version):
        raise ReleaseError(f"GitHub gave the release {release['tag_name']} for {tag_of(version or found)}")
    prerelease = is_prerelease(found) or bool(release.get("prerelease"))
    if version is None and prerelease:
        raise ReleaseError(f"the latest release of {repository}, {found}, is a pre-version: give its number to install it")
    if release.get("draft"):
        raise ReleaseError(f"the release {found} is a draft")
    assets = {asset.get("name"): asset.get("browser_download_url") for asset in release.get("assets") or []
              if isinstance(asset, dict)}
    if not assets.get(archive_name(found)):
        raise ReleaseError(f"the release {found} has no archive {archive_name(found)}")
    if not assets.get(bundle_name(found)):
        raise ReleaseError(f"the release {found} has no attestation ({bundle_name(found)}): refused")
    return {"version": found, "prerelease": prerelease, "archive": assets[archive_name(found)],
            "bundle": assets[bundle_name(found)]}


def version_key(version):
    """What orders the versions: 1.2.0-rc.1 < 1.2.0-rc.2 < 1.2.0 < 1.2.1. ReleaseError when it is not one."""
    match = VERSION_PATTERN.fullmatch(version or "")
    if not match:
        raise ReleaseError(f"{version!r} is not a version of Nebula")
    major, minor, patch, pre, number = match.groups()
    return int(major), int(minor), int(patch), 0 if pre else 1, int(number or 0)


def major_of(version):
    return version_key(version)[0]


def release_url(version, repository=REPOSITORY):
    """The page of a version on GitHub, with its notes: built here, never taken from what GitHub answers."""
    return f"https://github.com/{repository}/releases/tag/{tag_of(version)}"


def list_releases(api=None, repository=REPOSITORY):
    """Every published version of Nebula, read anonymously from GitHub: [{"version", "prerelease", "notes"}], the
    drafts and the tags that are not versions left out. ReleaseError when GitHub cannot be read."""
    api = (api or test_variable("NEBULA_FORGE_GITHUB_API", GITHUB_API)).rstrip("/")
    found = []
    for page in range(1, RELEASES_PAGES + 1):
        batch = fetch_json(f"{api}/repos/{repository}/releases?per_page={RELEASES_PER_PAGE}&page={page}")
        if batch is None:
            raise ReleaseError(f"GitHub knows no repository {repository}")
        if not isinstance(batch, list):
            raise ReleaseError(f"GitHub did not answer a list of the releases of {repository}")
        for entry in batch:
            if not isinstance(entry, dict) or entry.get("draft") or not isinstance(entry.get("tag_name"), str):
                continue
            tag = entry["tag_name"]
            if not tag.startswith("v") or not VERSION_PATTERN.fullmatch(tag[1:]):
                continue
            version = tag[1:]
            notes = entry.get("body") if isinstance(entry.get("body"), str) else ""
            found.append({"version": version, "prerelease": is_prerelease(version) or bool(entry.get("prerelease")),
                          "notes": notes})
        if len(batch) < RELEASES_PER_PAGE:
            break
    return found


def choose_update(installed, releases):
    """The version sudo nebula update proposes to a server at installed, or None when it is up to date (ADR 0040).

    A server in a stable version is never proposed a pre-version; one in a pre-version is proposed the newer ones too.
    Versions are skipped within a major: the newest of the major of the server. A new major is proposed only once the
    server has the newest version of its own major, and only the next major, never two at once: the migrations of a
    major start from the last version of the one before. A server whose version is not one of Nebula (an archive built
    by hand) is proposed the newest stable version."""
    try:
        current = version_key(installed)
    except ReleaseError:
        current = None
    testing = current is not None and is_prerelease(installed)
    candidates = [release for release in releases
                  if (testing or not release["prerelease"])
                  and (current is None or version_key(release["version"]) > current)]
    if not candidates:
        return None
    newest = max(candidates, key=lambda release: version_key(release["version"]))
    if current is None:
        return newest
    same = [release for release in candidates if major_of(release["version"]) == current[0]]
    if same:
        return max(same, key=lambda release: version_key(release["version"]))
    following = min(major_of(release["version"]) for release in candidates)
    return max((release for release in candidates if major_of(release["version"]) == following),
               key=lambda release: version_key(release["version"]))


def notes_between(installed, target, releases):
    """The releases from installed (left out) to target (kept), the newest first: what an update to target brings. A
    pre-version on the way counts only for a server in a pre-version."""
    try:
        current = version_key(installed)
    except ReleaseError:
        current = None
    testing = current is not None and is_prerelease(installed)
    last = version_key(target["version"])
    between = [release for release in releases
               if (current is None or version_key(release["version"]) > current)
               and version_key(release["version"]) <= last
               and (testing or not release["prerelease"] or release["version"] == target["version"])]
    if current is None:
        between = [target]
    return sorted(between, key=lambda release: version_key(release["version"]), reverse=True)


# What a terminal would take for a command: every control character, the end of a line and a tab aside.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text):
    """Text from GitHub or an archive, made safe to print: no escape sequence reaches the terminal of root."""
    return CONTROL.sub("", text.replace("\r\n", "\n"))


def upgrading_section(archive, version):
    """What updating to the major of version asks of the owner: the section "## <major>" of UPGRADING.md in the archive
    (verified first), read without unpacking it; None when the archive says nothing of it."""
    major = major_of(version)
    try:
        with tarfile.open(archive, "r:*") as tar:
            member = tar.getmember(f"nebula-{version}/{UPGRADING}")
            if not member.isfile() or member.size > 1024 * 1024:
                return None
            with tar.extractfile(member) as file:
                text = file.read().decode("utf-8", "replace")
    except (KeyError, tarfile.TarError, OSError):
        return None
    lines, inside = [], False
    for line in printable(text).splitlines():
        if line.startswith("## "):
            inside = line[3:].strip() == str(major)
            continue
        if inside:
            lines.append(line)
    section = "\n".join(lines).strip()
    return section or None


def obtain_gh(workdir):
    """A gh to check attestations with: the pinned one, downloaded into workdir and checked against its SHA-256."""
    if given := test_variable("NEBULA_FORGE_GH"):
        return given
    machine = MACHINES.get(platform.machine().lower())
    if machine is None or not sys.platform.startswith("linux"):
        raise ReleaseError(f"no pinned GitHub CLI for {sys.platform} on {platform.machine()}")
    name = f"gh_{GH_VERSION}_linux_{machine}"
    base = test_variable("NEBULA_FORGE_GH_DOWNLOAD", GH_DOWNLOAD).rstrip("/")
    archive = pathlib.Path(workdir) / f"{name}.tar.gz"
    download(f"{base}/v{GH_VERSION}/{name}.tar.gz", archive)
    if sha256_of(archive) != GH_SHA256[machine]:
        raise ReleaseError(f"the GitHub CLI {GH_VERSION} downloaded is not the pinned one (SHA-256): refused")
    target = pathlib.Path(workdir) / "gh"
    with tarfile.open(archive) as tar:
        member = tar.getmember(f"{name}/bin/gh")
        if not member.isfile():
            raise ReleaseError(f"the GitHub CLI {GH_VERSION} has no bin/gh")
        with tar.extractfile(member) as source, open(target, "wb") as output:
            shutil.copyfileobj(source, output)
    target.chmod(0o700)
    return str(target)


def verify_archive(archive, bundle, version, gh, workdir, repository=REPOSITORY):
    """Checks that archive was built from repository, at the tag of version, by its release workflow, on a runner of
    GitHub, by the attestation in bundle. Returns the verified certificate; ReleaseError otherwise."""
    name = pathlib.Path(archive).name
    ref = f"refs/tags/{tag_of(version)}"
    home = pathlib.Path(workdir) / "gh-home"
    home.mkdir(mode=0o700, exist_ok=True)
    environment = {key: os.environ[key] for key in KEPT_VARIABLES if key in os.environ}
    environment.setdefault("PATH", "/usr/bin:/bin")
    # Its own empty home: no login, and Sigstore's trusted root cached there, removed with the folder.
    environment.update({
        "HOME": str(home), "GH_CONFIG_DIR": str(home / "config"), "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_CACHE_HOME": str(home / "cache"), "XDG_DATA_HOME": str(home / "data"),
        "XDG_STATE_HOME": str(home / "state"), "GH_NO_UPDATE_NOTIFIER": "1", "GH_PROMPT_DISABLED": "1",
        "GH_SPINNER_DISABLED": "1", "NO_COLOR": "1",
    })
    command = [gh, "attestation", "verify", str(archive), "--repo", repository, "--bundle", str(bundle),
               "--signer-workflow", f"{repository}/{RELEASE_WORKFLOW}", "--source-ref", ref,
               "--deny-self-hosted-runners", "--format", "json"]
    refused = f"the attestation of {name} does not prove it was built from {repository} at the tag {tag_of(version)}"
    try:
        result = subprocess.run(command, capture_output=True, text=True, env=environment, timeout=VERIFY_TIMEOUT,
                                stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReleaseError(f"cannot check the attestation of {name}: {error}") from None
    if result.returncode != 0:
        said = " ".join(line.strip() for line in result.stderr.splitlines() if line.strip())[-500:]
        raise ReleaseError(f"{refused}: refused ({said or f'gh exited with {result.returncode}'})")
    try:
        verified = json.loads(result.stdout)
    except ValueError:
        raise ReleaseError(f"{refused}: gh gave no result") from None
    if not isinstance(verified, list) or not verified:
        raise ReleaseError(f"{refused}: no attestation matched")
    # gh enforced the policy; the certificate and the subject are read again here, so that a gh that would ignore a
    # flag cannot let another archive pass.
    digest = sha256_of(archive)
    source = f"https://github.com/{repository}".lower()
    signer = f"https://github.com/{repository}/{RELEASE_WORKFLOW}@{ref}".lower()
    for entry in verified:
        try:
            result_of = entry["verificationResult"]
            certificate = result_of["signature"]["certificate"]
            subjects = result_of["statement"]["subject"]
        except (KeyError, TypeError):
            raise ReleaseError(f"{refused}: gh gave an attestation without its certificate") from None
        if str(certificate.get("sourceRepositoryURI", "")).lower() != source:
            raise ReleaseError(f"{refused}: it comes from {certificate.get('sourceRepositoryURI')}")
        if certificate.get("sourceRepositoryRef") != ref:
            raise ReleaseError(f"{refused}: it was built from {certificate.get('sourceRepositoryRef')}")
        if str(certificate.get("buildSignerURI", "")).lower() != signer:
            raise ReleaseError(f"{refused}: it was signed by {certificate.get('buildSignerURI')}")
        if certificate.get("runnerEnvironment") != "github-hosted":
            raise ReleaseError(f"{refused}: it was built on a runner not hosted by GitHub")
        if not any(isinstance(subject, dict) and (subject.get("digest") or {}).get("sha256") == digest
                   for subject in subjects or []):
            raise ReleaseError(f"{refused}: it is about another file")
    return verified[0]["verificationResult"]["signature"]["certificate"]


def fetch_verified(workdir, version=None, report=print):
    """Downloads the release of version, or the latest stable one, into workdir, and checks its attestation.
    Returns (release, path of the archive): only then may the archive be unpacked."""
    workdir = pathlib.Path(workdir)
    if version is None:
        report(f"Looking for the latest stable version of Nebula on github.com/{REPOSITORY}...")
    release = find_release(version)
    version = release["version"]
    kind = "the pre-version" if release["prerelease"] else "the version"
    report(f"Downloading {kind} {version} of Nebula ({archive_name(version)})...")
    archive = workdir / archive_name(version)
    bundle = workdir / bundle_name(version)
    download(release["archive"], archive)
    download(release["bundle"], bundle, limit=16 * 1024 * 1024)
    report(f"Checking its attestation: built from {REPOSITORY}, at the tag {tag_of(version)}, by {RELEASE_WORKFLOW}...")
    verify_archive(archive, bundle, version, obtain_gh(workdir), workdir)
    report("The attestation is verified.")
    return release, archive


def root_files(member, path):
    """tarfile's data filter (no absolute path, no way out of the folder, no device, no setuid), and root as owner."""
    member = tarfile.data_filter(member, path)
    return member.replace(uid=0, gid=0, uname="root", gname="root", deep=False)


def restore_cut_release(release_dir):
    """A Forge cut between the two renames of unpack() leaves the installed version aside, in its staging folder: it is
    put back, then every staging folder left goes."""
    leftovers = sorted(release_dir.parent.glob(f"{STAGING_PREFIX}*"))
    if not release_dir.exists():
        for leftover in leftovers:
            if (leftover / "previous").is_dir():
                (leftover / "previous").rename(release_dir)
                break
    for leftover in leftovers:
        shutil.rmtree(leftover, ignore_errors=True)


def unpack(archive, version=None, release_dir=None, required=(FORGE_ENTRY,)):
    """Unpacks an archive into the folder of the platform, in place of the version there, at once; returns the folder.

    version is the one the attestation proved: the archive must then hold nebula-<version>/ alone, and its VERSION say
    it. None for an archive given by hand (sudo nebula update --from): one folder nebula-<something>/. required are the
    paths the release must hold. The archive is unpacked into a staging folder next to the release (.release-*),
    checked, then renamed onto it, the installed one moved aside first and put back if the rename fails; a Forge cut
    between the two renames finds it back at its next run. The SHA-256 of the archive is noted in the release
    (ARCHIVE_MARK): the same archive is not unpacked twice. sudo nebula update uses this function too."""
    release_dir = pathlib.Path(release_dir or test_variable("NEBULA_FORGE_RELEASE_DIR", RELEASE_DIR))
    name = pathlib.Path(archive).name
    release_dir.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    restore_cut_release(release_dir)
    digest = sha256_of(archive)
    mark = release_dir / ARCHIVE_MARK
    if mark.is_file() and mark.read_text().strip() == digest:
        return release_dir
    staging = pathlib.Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=release_dir.parent))
    try:
        try:
            with tarfile.open(archive, "r:*") as tar:
                members = tar.getmembers()
                if version is not None:
                    top = f"nebula-{version}"
                    for member in members:
                        if member.name.rstrip("/") != top and not member.name.startswith(f"{top}/"):
                            raise ReleaseError(f"{name} holds {member.name!r}, outside of {top}/")
                else:
                    tops = {pathlib.PurePosixPath(member.name).parts[0] for member in members if member.name.strip("/")}
                    if len(tops) != 1 or not TOP_FOLDER.fullmatch(next(iter(tops))) or any(
                            member.name.startswith("/") for member in members):
                        raise ReleaseError(
                            f"{name} is not an archive of Nebula: it must hold one folder, nebula-<version>/")
                    top = next(iter(tops))
                tar.extractall(staging, filter=root_files)
        except (tarfile.TarError, OSError) as error:
            raise ReleaseError(f"{name} cannot be unpacked: {error}") from None
        unpacked = staging / top
        if version is not None:
            try:
                said = (unpacked / "VERSION").read_text().strip()
            except OSError:
                said = None
            if said != version:
                raise ReleaseError(f"{name} says it is the version {said}, not {version}")
        missing = [path for path in required if not (unpacked / path).exists()]
        if missing:
            raise ReleaseError(f"{name} is not a release of Nebula: it lacks {', '.join(missing)}")
        (unpacked / ARCHIVE_MARK).write_text(digest + "\n")
        (unpacked / ARCHIVE_MARK).chmod(0o644)
        unpacked.chmod(0o755)
        previous = staging / "previous"
        if release_dir.exists():
            release_dir.rename(previous)
        try:
            unpacked.rename(release_dir)
        except OSError as error:
            if previous.exists():
                previous.rename(release_dir)
            raise ReleaseError(f"cannot put {top} into {release_dir}: {error}") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return release_dir


def parse_arguments(argv):
    parser = argparse.ArgumentParser(
        prog="nebula-bootstrap",
        description="Download a published version of Nebula, check its attestation, then open the Forge.")
    parser.add_argument("--release", metavar="VERSION", type=parse_release,
                        help="install this version, e.g. 1.2.0 or the pre-version 1.2.0-rc.1 (default: the latest "
                             "stable version)")
    return parser.parse_args(argv)


def parse_release(text):
    try:
        return parse_version(text)
    except ReleaseError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def installation(state_file=None, config_file=None):
    """What the Forge left on this server: "installed", "in-progress" or None, read before anything is replaced. The
    state is the one of the Forge (state.py, the entry "install"), read here without importing it."""
    state_file = pathlib.Path(state_file or test_variable("NEBULA_FORGE_STATE", STATE_FILE))
    config_file = pathlib.Path(config_file or test_variable("NEBULA_FORGE_CONFIG", CONFIG_FILE))
    status = None
    if state_file.exists():
        try:
            steps = json.loads(state_file.read_text()).get("steps") or {}
            status = (steps.get(INSTALL_ENTRY) or {}).get("status")
        except (OSError, ValueError, AttributeError) as error:
            raise ReleaseError(f"cannot read the state of the Forge, {state_file} ({error}): nothing was replaced; "
                               "run sudo nebula install, which reads it") from None
    if status == "done":
        return "installed"
    if status is not None:
        return "in-progress"
    return "installed" if config_file.exists() else None


def resume(release_dir, arguments):
    """An installation in progress goes on with the version it unpacked: the Forge reads its state first."""
    entry = release_dir / FORGE_ENTRY
    try:
        version = (release_dir / "VERSION").read_text().strip()
    except OSError:
        version = "unknown"
    print(f"An installation of Nebula {version} is in progress on this server: nothing is downloaded, the Forge "
          "takes it up where it stopped.", flush=True)
    if arguments.release and arguments.release != version:
        print(f"The version {arguments.release} asked for is not installed: install it, once this installation is "
              "done, with sudo nebula update.", flush=True)
    sys.stderr.flush()
    try:
        os.execv(sys.executable, [sys.executable, "-I", str(entry), "install"])
    except OSError as error:
        raise ReleaseError(f"cannot open the Forge, {entry}: {error}") from None


def bootstrap(argv):
    arguments = parse_arguments(argv)
    if not running_as_root():
        raise ReleaseError("the installation of Nebula needs root: paste the line with sudo")
    found = installation()
    if found == "installed":
        raise ReleaseError("Nebula is already installed on this server: sudo nebula update installs a new version, "
                           "and the installed one was not replaced")
    if found == "in-progress":
        release_dir = pathlib.Path(test_variable("NEBULA_FORGE_RELEASE_DIR", RELEASE_DIR))
        if (release_dir / FORGE_ENTRY).is_file():
            resume(release_dir, arguments)
    with tempfile.TemporaryDirectory(prefix="nebula-bootstrap-") as workdir:
        release, archive = fetch_verified(workdir, arguments.release)
        version = release["version"]
        release_dir = unpack(archive, version)
        print(f"Unpacked into {release_dir}.")
    kind = "the pre-version" if release["prerelease"] else "the version"
    print(f"\nNebula {version} is about to be installed ({kind} {version}). The Forge opens now.\n", flush=True)
    entry = release_dir / FORGE_ENTRY
    sys.stderr.flush()
    try:
        os.execv(sys.executable, [sys.executable, "-I", str(entry), "install"])
    except OSError as error:
        raise ReleaseError(f"cannot open the Forge, {entry}: {error}") from None


def main(argv=None):
    try:
        bootstrap(sys.argv[1:] if argv is None else argv)
    except ReleaseError as error:
        print(f"nebula-bootstrap: error: {error}. Nothing of it was run.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("nebula-bootstrap: interrupted. Nothing of it was run.", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
