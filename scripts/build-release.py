#!/usr/bin/env python3
"""build-release: makes the files a tag of Nebula publishes, for the workflow .github/workflows/release.yml.

    scripts/build-release.py --tag v1.2.0 --output dist
                                 check that the tag is v$(cat VERSION), then write into dist:
                                 nebula-<version>.tar.gz   the archive of the version, made by git archive of HEAD,
                                                           its top folder nebula-<version>/, without what
                                                           .gitattributes marks export-ignore (verify.yml, the
                                                           recipes of the maintainer, the tests, the documents)
                                 nebula-bootstrap.py       the bootstrap pasted in SSH (forge/nebula_forge/release.py)

Refused (exit code 1): a tag that is not v<VERSION>, a VERSION that is not 1.x.y or 1.x.y-rc.n, an archive that would
hold a file of the maintainer or lack the Forge, a major version (2.0.0 on) whose UPGRADING.md does not say, under
"## <major>", what updating to it asks of the owner. With GITHUB_OUTPUT set, it also writes there version, prerelease
(true or false), archive and bootstrap, for the next steps of the workflow.

Run from the root of nebula-forge, or anywhere with --root. Only the Python standard library is used.
"""

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.(0|[1-9][0-9]*))?")
BOOTSTRAP = "forge/nebula_forge/release.py"
FORGE_ENTRY = "forge/bin/nebula-forge"
# Never in the archive (ADR 0040, #245): the same paths as the export-ignore of .gitattributes, checked once more.
LEFT_OUT = ("playbooks/verify.yml", "playbooks/inventory/verify.yml", "ansible.cfg", "tests/", "docs/", "prototypes/",
            ".github/", "scripts/find-secret-files.py", "scripts/build-release.py")
LEFT_OUT_PATTERN = re.compile(r"scripts/wizard-phone(-[^/]*)?\.sh")
# What the Forge needs in the archive to apply it (forge/nebula_forge/update.py, apply.py, #244).
NEEDED = ("VERSION", FORGE_ENTRY, "forge/nebula_forge/__init__.py", "forge/ansible.cfg", "forge/inventory.yml",
          "forge/requirements-ansible.txt", "requirements.yml", "playbooks/site.yml")


# What updating to a major version asks of the owner: a section "## <major>" each, required from the major 2 on.
UPGRADING = "UPGRADING.md"


class BuildError(Exception):
    pass


def has_section(archive, member, major):
    """Whether UPGRADING.md, in the archive, says something under "## <major>"."""
    try:
        with tarfile.open(archive) as tar, tar.extractfile(member) as file:
            lines = file.read().decode("utf-8", "replace").splitlines()
    except (KeyError, AttributeError, tarfile.TarError, OSError):
        return False
    inside, said = False, False
    for line in lines:
        if line.startswith("## "):
            inside = line[3:].strip() == str(major)
        elif inside and line.strip():
            said = True
    return said


def build(root, tag, output):
    root = pathlib.Path(root)
    version = (root / "VERSION").read_text().strip()
    if not VERSION_PATTERN.fullmatch(version):
        raise BuildError(f"VERSION holds {version!r}, not 1.x.y nor 1.x.y-rc.n")
    if tag != f"v{version}":
        raise BuildError(f"the tag {tag} is not that of VERSION, v{version}: bump VERSION in the commit of the tag")
    output = pathlib.Path(output)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"nebula-{version}.tar.gz"
    top = f"nebula-{version}/"
    subprocess.run(["git", "-C", str(root), "archive", "--format=tar.gz", f"--prefix={top}", "-o", str(archive.resolve()),
                    "HEAD"], check=True)
    with tarfile.open(archive) as tar:
        names = [member.name.removeprefix(top) for member in tar.getmembers()]
    for name in names:
        if any(name == path.rstrip("/") or name.startswith(path) for path in LEFT_OUT) or LEFT_OUT_PATTERN.fullmatch(name):
            raise BuildError(f"the archive would hold {name}, which stays with the maintainer: see .gitattributes")
    for needed in NEEDED:
        if needed not in names:
            raise BuildError(f"the archive would lack {needed}")
    major = int(version.split(".")[0])
    if major > 1 and not has_section(archive, top + UPGRADING, major):
        raise BuildError(f"{version} is a major version: {UPGRADING} must say, under ## {major}, what updating to it "
                         "asks of the owner (sudo nebula update shows it before asking)")
    bootstrap = output / "nebula-bootstrap.py"
    shutil.copyfile(root / BOOTSTRAP, bootstrap)
    return {"version": version, "prerelease": "true" if "-" in version else "false", "archive": str(archive),
            "bootstrap": str(bootstrap)}


def main():
    parser = argparse.ArgumentParser(prog="build-release", description="Make the files a tag of Nebula publishes.")
    parser.add_argument("--tag", required=True, help="the tag pushed, v<VERSION>")
    parser.add_argument("--output", required=True, help="the folder to write into")
    parser.add_argument("--root", default=str(ROOT), help="the root of nebula-forge (default: that of this script)")
    arguments = parser.parse_args()
    try:
        built = build(arguments.root, arguments.tag, arguments.output)
    except (BuildError, OSError, subprocess.CalledProcessError) as error:
        print(f"build-release: error: {error}", file=sys.stderr)
        return 1
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a") as file:
            file.writelines(f"{key}={value}\n" for key, value in built.items())
    for key, value in built.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
