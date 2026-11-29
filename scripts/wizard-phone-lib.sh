#!/usr/bin/env bash
# Shared by the recipes of the phone (scripts/wizard-phone*.sh), sourced after their own wizard library: what they know
# of the server, read on the server itself through WireGuard, and the application of nebula-forge the way the owner
# updates it, by sudo nebula update (ADR 0038, ADR 0040). Neither Vault, keychain nor configuration repository: the
# workstation of the maintainer is a Device, Linux or macOS, its SSH key one of ops. Never run on its own.

FORGE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$FORGE"   # ansible.cfg, which names the inventory of verify.yml

SERVER=ops@10.8.0.1
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)
SCP=(scp -q -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)
# The configuration of the installation, readable by root alone (forge/nebula_forge/paths.py).
FORGE_CONFIG=/etc/nebula/forge/config.json
# What sudo nebula update says once the roles are applied (forge/nebula_forge/update.py).
APPLIED_UNCHANGED="The base of the server is applied: 0 changed."

# The tools every recipe needs; each adds its own.
RECIPE_TOOLS=(ssh scp curl git python3 ansible-playbook)

# setting NAME: a setting of the installation, read in the configuration of the server with sudo as ops, filtered on the
# server: only that value crosses WireGuard. Never asked for a secret.
setting() {
  "${SSH[@]}" "$SERVER" sudo python3 -I - "$1" "$FORGE_CONFIG" <<'PY' || {
import json, sys
value = json.load(open(sys.argv[2])).get(sys.argv[1])
print("" if value is None else value)
PY
    printf 'Cannot read %s on the server: is this workstation on WireGuard, its key one of ops, and the server one the\n' "$1" >&2
    printf 'Forge installed?\n' >&2
    return 1
  }
}

# organization: the organization of the Protos, as the owner connected it from the Observatory (its connection is
# organization, ADR 0035); empty when it is not connected.
organization() {
  "${SSH[@]}" "$SERVER" "sudo -u dev nebula github connection list --json" | python3 -c '
import json, sys
try:
    connections = json.load(sys.stdin)["connections"]
except (ValueError, KeyError):
    connections = []
print(next((each["account"] for each in connections if each.get("id") == "organization"), ""))'
}

# ask_observatory_password: the password of the Observatory, whose digest alone the server keeps: asked once, without
# echo, unless NEBULA_OBSERVATORY_PASSWORD holds it; exported for playbooks/verify.yml, never on a command line.
ask_observatory_password() {
  if [[ -z "${NEBULA_OBSERVATORY_PASSWORD:-}" ]]; then
    read -rsp "  The password of the Observatory: " NEBULA_OBSERVATORY_PASSWORD < /dev/tty
    printf '\n'
  fi
  export NEBULA_OBSERVATORY_PASSWORD
}

# observatory_login_body: the body of POST /api/login, with that password, on the standard output.
observatory_login_body() {
  python3 -c 'import json, os; print(json.dumps({"password": os.environ.get("NEBULA_OBSERVATORY_PASSWORD", "")}))'
}

# apply_nebula LOG: applies this nebula-forge on the server as the owner would update it: an archive of its HEAD, made
# by scripts/build-release.py (or the archive NEBULA_ARCHIVE names), copied to the home of ops, then applied by
# sudo nebula update --from, which checks nothing of it (ADR 0040). What the Forge prints goes to the terminal and to LOG.
apply_nebula() {
  local log="$1" archive work="" name status version
  version=$(cat "$FORGE/VERSION")
  if [[ -n "${NEBULA_ARCHIVE:-}" ]]; then
    archive="$NEBULA_ARCHIVE"
  else
    if [[ -n "$(git -C "$FORGE" status --porcelain)" ]]; then
      warn "nebula-forge has changes that are not committed: the archive holds its HEAD alone."
    fi
    work=$(mktemp -d)
    if ! python3 "$FORGE/scripts/build-release.py" --tag "v$version" --output "$work" > /dev/null; then
      rm -rf "$work"
      warn "scripts/build-release.py could not make the archive: read the message above."
      return 1
    fi
    archive="$work/nebula-$version.tar.gz"
  fi
  name=$(basename "$archive")
  if ! "${SCP[@]}" "$archive" "$SERVER:$name"; then
    [[ -n "$work" ]] && rm -rf "$work"
    warn "the archive could not be copied to $SERVER."
    return 1
  fi
  "${SSH[@]}" "$SERVER" "sudo nebula update --from \"\$HOME/$name\"" 2>&1 | tee "$log"
  status=${PIPESTATUS[0]}
  "${SSH[@]}" "$SERVER" "rm -f \"\$HOME/$name\"" || true
  [[ -n "$work" ]] && rm -rf "$work"
  return "$status"
}

# applied_unchanged LOG: did that application of the roles change nothing?
applied_unchanged() { grep -qF "$APPLIED_UNCHANGED" "$1"; }

# apply_once: applies this nebula-forge on the server; fails, having said why.
apply_once() {
  local log status=0
  log=$(mktemp)
  apply_nebula "$log" || { warn "sudo nebula update failed: read the message above."; status=1; }
  rm -f "$log"
  return "$status"
}

# apply_unchanged: applies it again, which must change nothing ("0 changed", where the Forge says it); fails, having said
# why.
apply_unchanged() {
  local log status=0
  log=$(mktemp)
  if ! apply_nebula "$log"; then
    warn "sudo nebula update failed: read the message above."; status=1
  elif ! applied_unchanged "$log"; then
    warn "This application changed something: read the changed tasks above."; status=1
  fi
  rm -f "$log"
  return "$status"
}

# run_verify: the proof of the maintainer, playbooks/verify.yml, from this workstation (ansible.cfg names its inventory).
run_verify() { ansible-playbook playbooks/verify.yml; }

# need_tools TOOL...: stops when one of the tools of the recipe is missing.
need_tools() {
  local tool
  for tool in "${RECIPE_TOOLS[@]}" "$@"; do
    if ! command -v "$tool" > /dev/null 2>&1; then printf '%s is missing.\n' "$tool" >&2; exit 1; fi
  done
}
