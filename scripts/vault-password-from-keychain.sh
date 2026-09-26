#!/usr/bin/env bash
# Prints the Ansible Vault password stored in the macOS Keychain.
# ansible.cfg uses this script as vault_password_file, so the password is never typed.
#
# Store the password once (you will be prompted for it):
#   security add-generic-password -a "$USER" -s nebula-vault -w
#
# The Keychain item name can be changed with NEBULA_VAULT_KEYCHAIN_SERVICE.
set -euo pipefail

service="${NEBULA_VAULT_KEYCHAIN_SERVICE:-nebula-vault}"

if ! command -v security >/dev/null 2>&1; then
  echo "error: the macOS 'security' command is missing; nebula-forge must run from a Mac" >&2
  exit 1
fi

if ! security find-generic-password -a "$USER" -s "$service" -w 2>/dev/null; then
  echo "error: no Vault password in the Keychain for service '$service'" >&2
  echo "store it with: security add-generic-password -a \"\$USER\" -s $service -w" >&2
  exit 1
fi
