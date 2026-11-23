#!/usr/bin/env python3
"""Reads and writes the settings of main.yml for the installation wizard, line by line.

Only the line of a setting changes: the comments and the layout of the file stay as they are.
Only the Python standard library is used.

Usage:
  nebula-inventory.py get <main.yml> <key>                          value of a top-level setting
  nebula-inventory.py set <main.yml> <key> <value>                  replaced, or added at the end
  nebula-inventory.py devices <main.yml>                            "<name>\\t<ssh_public_key>" per Device
  nebula-inventory.py set-device <main.yml> <device> <field> <value>
  nebula-inventory.py placeholder <value>                           exit 0 for a value of the example
"""

import ipaddress
import json
import re
import sys

DEVICE_RE = re.compile(r"^(\s*)-\s*name:\s*(.*)$")
FIELD_RE = re.compile(r"^(\s+)([A-Za-z_]+):(.*)$")


def read(path):
    with open(path) as file:
        return file.read()


def write(path, text):
    with open(path, "w") as file:
        file.write(text)


def parse_value(raw):
    """The scalar after "key:", without its quotes and its trailing comment."""
    raw = raw.strip()
    if raw.startswith('"'):
        return json.JSONDecoder().raw_decode(raw)[0]
    if raw.startswith("'"):
        end = re.match(r"'((?:[^']|'')*)'", raw)
        return end.group(1).replace("''", "'") if end else raw
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()


def get(path, key):
    pattern = re.compile("^" + re.escape(key) + r":(.*)$")
    for line in read(path).split("\n"):
        match = pattern.match(line)
        if match:
            return parse_value(match.group(1))
    return ""


def set_value(path, key, value):
    text = read(path)
    line = key + ": " + json.dumps(value)
    pattern = re.compile("(?m)^" + re.escape(key) + ":.*$")
    if pattern.search(text):
        text = pattern.sub(lambda m: line, text, count=1)
    else:
        text = text.rstrip("\n") + "\n\n" + line + "\n"
    write(path, text)


def devices(path):
    """[(name, {field: value})] of nebula_devices, in their order."""
    found, inside = [], False
    for line in read(path).split("\n"):
        if re.match(r"^nebula_devices:", line):
            inside = True
            continue
        if inside and line and not line[0].isspace() and not line.startswith("#"):
            break
        match = DEVICE_RE.match(line) if inside else None
        if match:
            found.append((parse_value(match.group(2)), {}))
            continue
        match = FIELD_RE.match(line) if inside and found else None
        if match:
            found[-1][1][match.group(2)] = parse_value(match.group(3))
    return found


def set_device(path, device, field, value):
    lines = read(path).split("\n")
    inside, current, indent, last, start = False, None, None, None, None
    for i, line in enumerate(lines):
        if re.match(r"^nebula_devices:", line):
            inside = True
            continue
        if inside and line and not line[0].isspace() and not line.startswith("#"):
            break
        if not inside:
            continue
        match = DEVICE_RE.match(line)
        if match:
            if current == device:
                break
            current, start = parse_value(match.group(2)), i
            continue
        match = FIELD_RE.match(line)
        if match and current == device:
            indent, last = match.group(1), i
            if match.group(2) == field:
                lines[i] = f"{indent}{field}: {json.dumps(value)}"
                write(path, "\n".join(lines))
                return
    if start is None or current != device:
        sys.exit(f"Device {device} not found in {path}")
    if last is None:
        last, indent = start, DEVICE_RE.match(lines[start]).group(1) + "  "
    lines.insert(last + 1, f"{indent}{field}: {json.dumps(value)}")
    write(path, "\n".join(lines))


def placeholder(value):
    """Is it empty, or one of the example values of inventory.example?"""
    value = value.strip()
    if not value or "REPLACE_WITH" in value or "AAAA..." in value or value == "my-protos":
        return True
    if value.endswith("/my-nebula-backups") or value.startswith("my-account/"):
        return True
    if value == "example.com" or value.endswith((".example.com", "@example.com")):
        return True
    try:
        return ipaddress.ip_address(value) in ipaddress.ip_network("203.0.113.0/24")
    except ValueError:
        return False


COMMANDS = {"get": 2, "set": 3, "devices": 1, "set-device": 4, "placeholder": 1}


def main(argv):
    if len(argv) < 2 or COMMANDS.get(argv[1]) != len(argv) - 2:
        sys.exit(__doc__)
    command, args = argv[1], argv[2:]
    if command == "get":
        sys.stdout.write(get(*args))
    elif command == "set":
        set_value(*args)
    elif command == "devices":
        for name, fields in devices(*args):
            print(f"{name}\t{fields.get('ssh_public_key', '')}")
    elif command == "set-device":
        set_device(*args)
    elif command == "placeholder":
        return 0 if placeholder(*args) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
