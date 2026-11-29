"""Filters of the observatory role. They run where Ansible runs: on the server itself, with the Forge (ADR 0038)."""

import hashlib
import pathlib


def observatory_sources(directory, excludes):
    """The files of the sources to send to the server, relative and sorted, without the excluded
    folders at the top of the sources (dependencies, build, tests), nor the files Finder leaves."""
    root = pathlib.Path(directory)
    if not (root / "package-lock.json").is_file():
        raise ValueError(f"no sources of the Observatory in {root}: package-lock.json is missing")
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.name != ".DS_Store" and path.relative_to(root).parts[0] not in excludes
    )


def observatory_sources_digest(directory, files):
    """A digest of the names and contents of the sources: the build runs again when it changes."""
    digest = hashlib.sha256()
    for name in files:
        content = (pathlib.Path(directory) / name).read_bytes()
        digest.update(f"{name}\0{len(content)}\0".encode())
        digest.update(content)
    return digest.hexdigest()


class FilterModule:
    def filters(self):
        return {
            "observatory_sources": observatory_sources,
            "observatory_sources_digest": observatory_sources_digest,
        }
