#!/usr/bin/env python3
"""Lists the files that hold a secret known only by its SHA-256, under the given directories.

The verification playbook runs it on the server to prove that the Cloudflare administrator
token never got there: the token itself never travels, only its hash. The candidates are the
runs of token characters ([A-Za-z0-9_-]) exactly as long as the secret.
Prints one path per line. Only the Python standard library is used.

Usage: find-secret-files.py <sha256> <length> <directory>...
"""

import hashlib
import os
import re
import sys

MAX_FILE_BYTES = 5 * 1024 * 1024
SKIPPED_DIRECTORIES = {".git", "node_modules"}


def holds_secret(path, pattern, digest):
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return False
        with open(path, "rb") as file:
            content = file.read()
    except OSError:
        return False
    return any(hashlib.sha256(match).hexdigest() == digest for match in pattern.findall(content))


def main():
    digest, length, directories = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    pattern = re.compile(rb"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{%d}(?![A-Za-z0-9_-])" % length)
    for directory in directories:
        for root, subdirectories, files in os.walk(directory):
            subdirectories[:] = [name for name in subdirectories if name not in SKIPPED_DIRECTORIES]
            for name in files:
                path = os.path.join(root, name)
                if not os.path.islink(path) and holds_secret(path, pattern, digest):
                    print(path)


if __name__ == "__main__":
    main()
