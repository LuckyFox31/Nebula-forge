# Nebula

Nebula turns a VPS into a remote development environment driven by Claude, that you use from any
device: your Mac, another computer or your phone. Claude Code runs on the server around the clock;
you talk to it from the Claude app, claude.ai or Claude Desktop, and watch what it builds live in
your browser.

`nebula-forge`, this repository, builds the whole server from a fresh Ubuntu install: one command pasted in an SSH
session downloads a published version, checks where it comes from, and opens an assistant in the terminal. Ansible
does the work underneath, on the server itself; you never run it.

> **Not to be confused with [slackhq/nebula](https://github.com/slackhq/nebula)**, the overlay
> networking tool. This Nebula is unrelated: it uses WireGuard for its private network.

## What you get

- **Protos**: each application, site or script you develop with Claude is a Proto, a plain Docker
  Compose project in its own folder, with its own Claude session and its own private GitHub
  repository. Everything a Proto needs (dependencies, dev server, database, tests) runs in its
  containers. Its Claude session runs in its enclosure, a hardened container that only sees the
  folder of the Proto, with a Docker limited to the Proto, and a `nebula` that starts, stops and
  exposes that Proto alone.
- **The Nursery**: a Claude session always open on the folder of the Protos. Ask it, from your phone,
  for a new Proto: it creates the repository, the folder and the Claude session of the Proto.
- **Previews**: any container of a Proto can be served on `<name>.<your-domain>`, with hot reload,
  behind Cloudflare Access (your email and a second factor).
- **code-server** (VS Code in the browser) on `code.<your-domain>/<proto>/`, for your Devices only: opened from the
  Observatory in the enclosure of each Proto, it stops itself once idle.
- **The Observatory** on `nebula.<your-domain>`, for your Devices only: the web application that
  supervises and drives Nebula, made for the phone first, behind its own password.
- **Nightly encrypted backups** with restic, and **alerts on your phone** with ntfy.
- **A server invisible from the Internet**: no TCP port open on its public IP, SSH through WireGuard
  only, every container locked away from the public interface.

One installation serves **one person**. Nebula is not multi-user, and it is not meant to host
production: when a Proto is ready, deploy it elsewhere.

## How it fits together

| Service | Reached through | Public exposure |
|---|---|---|
| SSH, administration (`sudo nebula ...`) | WireGuard only | None |
| code-server of a Proto (`code.<domain>/<proto>/`), Observatory (`nebula.<domain>`) | WireGuard only (their DNS points to `10.8.0.1`) | None |
| Previews (`<name>.<domain>`) | Cloudflare Tunnel, behind Cloudflare Access | Through Cloudflare only |
| Claude | Remote Control (outgoing connection), or SSH through WireGuard | None |

The only port open on the public IP is the UDP port of WireGuard (443 by default). Your Devices (Mac,
phone, other computers) join a private WireGuard network, `10.8.0.0/24`, with the server at
`10.8.0.1`. The tunnel is partial: only that network goes through it.

Everything runs on the server: no Mac, no Ansible and no configuration repository on your side. The settings and
secrets of your installation never go in this repository: they live on the server, in a file root alone reads
(`/etc/nebula/forge/config.json`), and in your **Recovery Kit**, an encrypted file you keep outside the server.

## Requirements

**A server**

- **Ubuntu 26.04 LTS**, freshly installed, nothing else. Other distributions and versions are not
  supported.
- Any hosting provider, as long as you get root or sudo over SSH with your key after a
  reinstallation, and a rescue console (your safety net).
- Recommended: **4 vCPU, 8 GB of RAM**. Each Proto runs its own containers, and Claude, code-server
  and Playwright are not light.
- A public IPv4 address. The server must not run a web server or a control panel.

**Accounts**

- **A domain on Cloudflare**: its DNS must be managed by Cloudflare (the free plan is enough), since
  the Previews go through a Cloudflare Tunnel and Cloudflare Access. Use a domain dedicated to Nebula:
  the assistant creates a wildcard record on it.
- **Cloudflare Zero Trust**, free plan, turned on, and an administrator token for the installation alone: the
  assistant says which permissions, then asks you to revoke it.
- **A GitHub account**, and a GitHub organization dedicated to your Protos (free): the Observatory creates a GitHub
  App there in one click, after the installation: the server reaches that organization, and the
  accounts you connect yourself later, on the repositories you choose, installed as Protos under the
  name you choose; the session of each Proto reaches only the repository of its Proto.
- **A Claude subscription** (Pro or Max). Remote Control needs a claude.ai login: an API key does not
  do.
- **An S3-compatible object storage** for the backups (OVHcloud Object Storage, or any other S3-compatible
  storage): a bucket and the keys of a user limited to it. The assistant can also leave the backups for later.
- Two-factor authentication on all of these accounts, and on your hosting provider and your mailbox.

**Your Devices**: the [WireGuard](https://www.wireguard.com/install/) app on each of them, and on
your phone the Claude app and the [ntfy](https://ntfy.sh) app. Any computer with an SSH client starts the
installation: macOS, Linux or Windows.

## Installation

Expect an hour or so for a first installation, mostly waiting for the server.

1. **Reinstall the server** with Ubuntu 26.04 LTS and your SSH key, as your hosting provider offers it.
2. **Log in over SSH** with that key, as the user your provider gives you, and paste:

   ```bash
   sudo python3 -c "$(curl -fsSL https://github.com/LuckyFox31/Nebula-forge/releases/latest/download/nebula-bootstrap.py)"
   ```

   The bootstrap downloads the latest version of Nebula, checks its attestation of provenance (it was built by the
   workflow of this repository, from its tag), and only then runs it. `--release 1.2.0-rc.1` picks another version.

3. **Follow the assistant**, in the terminal. It runs in a session of the server that survives a cut of SSH: run the
   same command again, or `sudo nebula install`, and it comes back to where it was. In order, it:

   1. checks the server: Ubuntu 26.04 LTS, root, an SSH session opened by key, a fresh server; it offers to turn off
      password logins, the login of root and to turn on the firewall, and stops if you refuse;
   2. asks whether you have a Recovery Kit, to rebuild a previous installation (see below);
   3. makes the WireGuard key of each Device, shown once as a QR code for a phone or as a file for a computer; the
      server keeps the public key alone;
   4. sets up Cloudflare with an administrator token it holds in memory only (the tunnel, the wildcard DNS record,
      Access with MFA), keeps two limited tokens, then asks you to revoke the administrator token;
   5. moves SSH to WireGuard: it waits until it sees you log in as `ops` through WireGuard, then closes the public
      access, and opens it again by itself if no new login comes; it deletes the initial user of your provider;
   6. sets the passwords of the Observatory and of code-server, offers the alerts on your phone and the backups, logs
      Claude in with your claude.ai account, then applies everything;
   7. runs the Checkup, then shows your addresses, the passwords it generated and your Recovery Kit, once.

   Keep the SSH session open while it runs: if you ever lock yourself out, the rescue console of your hosting provider
   gets you back in.

4. **Connect the organization of the Protos** from the Observatory, on its first launch (Account): it creates a
   private GitHub App on a GitHub organization dedicated to your Protos. Until then, Protos are local.

The assistant never sees the public IP of the server from the outside: to check that no TCP port answers there, run
`scripts/scan-tcp-ports.py <public IP>` from a Device, off WireGuard; the Checkup reminds you of it.

### The Recovery Kit

A file encrypted with a passphrase shown once, which holds the whole configuration of the installation and its
secrets, the keys of the GitHub Apps included: with it and your backups, a new server becomes your Nebula again. It
never goes in the backups, which it unlocks. Download it where the assistant says (`scp ops@10.8.0.1:<file> .`), keep
it and its passphrase outside the server (a password manager), and make a new one after each change of the
configuration: the Observatory tells you when it is out of date.

```bash
sudo nebula export                  # a new Recovery Kit, with a new passphrase
gpg --decrypt nebula-recovery-kit-<domain>-<date>.asc   # opened by hand, on another computer
```

To rebuild, reinstall a server, copy the kit to it (`scp`, while SSH is still public), paste the same command and answer
yes to the Recovery Kit: the assistant takes the whole configuration back, makes new keys for the Devices, asks for a
new Cloudflare administrator token and the login of Claude, then restores the backup you choose.

## Everyday use

- **Talk to Claude**: open the Nursery or the session of a Proto from the Claude app, claude.ai/code
  or Claude Desktop. Ask the Nursery for a new Proto; ask the Proto's session to expose its dev
  server as a Preview.
- **On the server**, as `dev`, the `nebula` command manages the Protos:

  ```bash
  nebula proto create <name>                      # GitHub repository, folder and Claude session
  nebula proto create --account <org> <name>      # in a connected organization that allows it
  nebula proto accounts                           # those it can be created in, the default one first
  nebula proto list                               # Protos, their Previews and their Claude session
  nebula proto expose <proto> <service> [--subdomain S] [--port P] [--no-input]
  nebula proto expose <proto> <service> --propose # the subdomain and port it would propose, in JSON
  nebula proto unexpose <proto> <service>
  nebula proto start <proto>                      # its containers, its Previews included
  nebula proto stop <proto>                       # without removing its containers
  nebula proto restart <proto> [service]          # the whole Proto, or a single service
  nebula proto logs <proto> <service> [--tail N] [--follow]
                                                  # its last lines (100 by default), then the new ones
  nebula proto delete <proto> [--volumes]         # session, Pulsars, containers, Previews and folder; volumes
                                                  # only with --volumes; its GitHub repository stays
  nebula session start|stop|restart <proto>       # its Claude session; nursery: the Nursery, never stopped
  nebula github token [<proto>]                   # a token of the GitHub App, one hour: the repository of the
                                                  # Proto alone, or the whole organization read only
  nebula github token --admin                     # every permission of the App: create, delete repositories
  nebula github connection list|start|complete|refresh|disconnect|reconnect
                                                  # the accounts of GitHub connected, each by its own private App
  nebula docker clean [--dry-run]                 # unused images, stopped containers, build cache; never a
                                                  # volume; --dry-run: the space it would free, in JSON
  nebula volume list [--json]                     # the volumes, their Proto, size and status (used, orphan)
  nebula volume delete <volume>                   # a volume and its data; refused while a container runs it
  nebula volume prune [<volume>...]               # the orphan volumes: no container, no Proto left
  nebula pulsar create <proto> <name> --shell <command> --schedule <OnCalendar> [--timeout M]
                                                  # a Pulsar: the command, on its schedule, in a throwaway
                                                  # clone of the Proto, never in its folder (ADR 0018)
  nebula pulsar create <proto> <name> --claude <prompt> --schedule <OnCalendar> [--model M] [--max-turns N]
                                                  # the same with a prompt, run by claude -p; model: default,
                                                  # opus, sonnet or haiku (which only reads); Claude may
                                                  # neither push nor use gh
  nebula pulsar create ... --modify               # either of them, its changes proposed: the runner commits
                                                  # them, force-pushes pulsar/<name> and opens one draft pull
                                                  # request, updated by the next Pulses; never main; GitHub only
  nebula pulsar list [<proto>] [--json]           # the Pulsars, of every Proto or of one
  nebula pulsar edit <proto> <name> [options]     # any option of create, checked again; --no-modify too
  nebula pulsar pause|resume <proto> <name>       # stop its timer, or start it again
  nebula pulsar pause-all|resume-all              # the global switch: each Pulse is skipped, and noted
  nebula pulsar run <proto> <name>                # a Pulse now, by its service, without waiting for it
  nebula pulsar sync                              # its timers again from the files, after a restore
  nebula pulsar delete <proto> <name>             # a Pulsar and its timer; its reports stay 90 days
  nebula pulse run <proto> <pulsar>               # a Pulse now, as its timer runs it
                                                  # your phone hears of it when it fails, or opens
                                                  # or updates its draft pull request
  nebula pulse list [<proto> [<pulsar>]] [--json] # the Pulses, newest first, with their status
  nebula pulse show <id> [--json]                 # the report of a Pulse, the end of its output included
  nebula skill inspect <address> [--json]         # the Skills of a GitHub repository (owner/repo, its URL,
                                                  # or .../tree/<branch>/<folder>), installing nothing
  nebula skill add <address> --skill <name>... --global
                                                  # copy them into the global Skills of every session,
                                                  # frozen at the commit of the source (ADR 0021)
  nebula skill add <address> --skill <name>... --proto <proto>
                                                  # the same into the repository of a Proto alone, never
                                                  # committed: its Pulsars see them once pushed. A name
                                                  # is global or of Protos, never both
  nebula skill list --global|--proto <proto> [--check] [--json]
                                                  # the Skills of a level, their source, commit and status,
                                                  # and whether those of a Proto are committed; with
                                                  # --check, whether their source has a newer commit
  nebula skill update <name>... --global|--proto <proto> [--force]
  nebula skill update --source <address> --global|--proto <proto> [--force]
                                                  # copy them again at the current commit of their source;
                                                  # never one modified in place, unless --force overwrites it
  nebula skill remove <name> --global|--proto <proto>
                                                  # a Skill, and what Nebula knows of it
  nebula config show --global|--proto <proto>     # the CLAUDE.md and settings.json of Claude of a level,
                                                  # in JSON, each with its SHA-256
  nebula config write settings|claude-md --global|--proto <proto> --expect <sha256|none>
                                                  # replace one with stdin, only if unchanged since read;
                                                  # never changes permissions.defaultMode, which Ansible
                                                  # enforces; those of a Proto are never committed
  nebula config mcp show --global|--proto <proto> # the MCP servers of a level, in JSON, and whether a
                                                  # token is missing; never a token
  nebula config mcp set <name> --global|--proto <proto> --expect <sha256|none>
                                                  # add or replace an MCP server read as JSON on stdin;
                                                  # its tokens go to ~/.config/nebula/mcp.env, or of a
                                                  # Proto to ~/.config/nebula/mcp/<proto>.env, for its
                                                  # enclosure alone; never backed up, referred to as
                                                  # ${NEBULA_MCP_...}
  nebula config mcp remove <name> --global|--proto <proto> --expect <sha256>
  nebula config plugin show --global|--proto <proto>
                                                  # the marketplaces and plugins of a level, in JSON, and
                                                  # the Skills of a plugin also copied as Skills
  nebula config plugin marketplace add <owner/repo> [--ref R] --global|--proto <proto>
  nebula config plugin marketplace remove <name> --global|--proto <proto>
  nebula config plugin install|enable|disable|update|uninstall <plugin@marketplace> --global|--proto <proto>
                                                  # through claude plugin, at the scope user, or project
                                                  # in the folder of the Proto, never committed
  ```

  The subdomains `code`, `nebula`, `dash`, `vpn` and `admin`, and the name `nursery`, are reserved.
- **The base of the server**, in SSH as `ops`, through WireGuard. Never change the server by hand: `nebula-forge`
  is the source of truth, applied by these commands alone.

  ```bash
  sudo nebula update                       # the next version: its attestation checked, its notes shown, applied
                                           # once you confirm, then the Checkup; nothing ever updates by itself
  sudo nebula update --check               # whether a version is available (the Observatory says it too)
  sudo nebula configure devices [add [<name>] | remove <name>]
                                           # the Devices of WireGuard: a new one gets its QR code or its file
  sudo nebula configure cloudflare         # the tunnel, the DNS and Access again, with a new administrator token
  sudo nebula configure backups            # set up or replace the backups
  sudo nebula configure alerts             # set up the alerts on your phone, or give them a new topic
  sudo nebula configure password observatory|code-server
  sudo nebula export                       # a new Recovery Kit
  nebula doctor [--json]                   # the Checkup: reads the server, changes nothing; more with sudo
  ```

- **Backups and restoration**: see [docs/backup-and-restore.md](docs/backup-and-restore.md).

## Secrets on the server

The configuration of the installation, `/etc/nebula/forge/config.json`, is readable by root alone; the Forge alone
writes it, and the Recovery Kit is its encrypted copy. Secrets that reach the server are limited tokens only: the
Cloudflare tunnel, a DNS-only Cloudflare token, the private key of the GitHub App of the organization of the Protos
(readable by the platform, never by the enclosure of a Proto, which only gets a one-hour token of its own repository),
that of the GitHub App of each account you connect from the Observatory, kept the same way and never backed up, the
ntfy topic and the backup credentials. One is wider: the Access token of the Observatory, which invites Guests on the
Previews. Cloudflare scopes it to the whole account, so prefer a Cloudflare account dedicated to Nebula. The passwords
of code-server and of the Observatory are never kept: only their digests are. The Cloudflare administrator token is
never written on the server: the assistant holds it in memory the time it needs it. The private key of a Device is
never kept either: shown once, then forgotten. The `dev` user, which runs the platform, is in the `docker` group and
therefore effectively root on the server: never put production secrets on it.

## Repository layout

| Path | Content |
|---|---|
| `forge/` | the Forge: the bootstrap, the assistant, `update`, `configure`, `export` and `doctor` (Python, standard library), and the pinned Ansible it runs on the server |
| `playbooks/` | `site.yml` (the whole server, applied by the Forge alone), `verify.yml` (the proof of the maintainer, never shipped) |
| `roles/` | one role per responsibility: `base`, `users`, `security`, `wireguard`, `docker`, `resources`, `traefik`, `cloudflared`, `devtools`, `code_server`, `platform_tools`, `enclosure`, `warden`, `claude`, `nebula_cli`, `observatory`, `first_light`, `monitoring`, `backup`; `cloudflare` holds no tasks, only the names of what the Forge sets at Cloudflare |
| `observatory/` | the Observatory: Vue 3 interface and Hono server in TypeScript, built on the server by the `observatory` role. Its tests (Vitest), types and build run in a container: `scripts/observatory-npm.sh run check`; `run demo` shows it on a workstation with sample data. See `observatory/README.md` |
| `scripts/` | the scan of the public IP from a Device, the build of a version, and the tools of the maintainer |
| `tests/` | tests of the Python filters and scripts: `python3 -m unittest discover tests` |
| `docs/` | user documentation, and the design records (in French) |

## For the maintainer

Nothing here is shipped to a server: the archive of a version leaves it out (`.gitattributes`).

- **A version** is a tag `v1.x.y` (or a pre-version `v1.x.y-rc.n`): the workflow `.github/workflows/release.yml`
  builds the archive (`scripts/build-release.py`), attests it and publishes it with the bootstrap. A pre-version is
  installed on a fresh server before each version.
- **Your own work**, on a server of yours: `scripts/build-release.py --tag v$(cat VERSION) --output dist`, copy the
  archive to the server, then `sudo nebula update --from <archive>`, which applies it without checking it.
- **The proof**, `playbooks/verify.yml`, from a workstation (Linux or macOS) that is a Device, on WireGuard, its SSH
  key one of `ops`: neither Vault nor configuration repository. It reads the settings in the configuration of the
  server with sudo, the organization of the Protos in its connections, and asks for the passwords of the Observatory
  and of code-server (or reads `NEBULA_OBSERVATORY_PASSWORD` and `NEBULA_CODE_SERVER_PASSWORD`):

  ```bash
  ansible-galaxy collection install -r requirements.yml   # once: the pinned collections, in .ansible/collections
  ansible-playbook playbooks/verify.yml                   # ansible.cfg names its inventory, playbooks/inventory/verify.yml
  ```

- **The recipes of the phone**, `scripts/wizard-phone*.sh`, validate a phase in real conditions: each applies an
  archive of the HEAD of `nebula-forge` by `sudo nebula update --from`, twice, the second with `0 changed`, runs
  `verify.yml`, then walks you through the phone.
- **Tests**: `python3 -m unittest discover tests`, `ansible-lint`, and `scripts/observatory-npm.sh run check`.

## License

Nebula is **source-available**, not open source: it is published under the
[PolyForm Noncommercial License 1.0.0](LICENSE). Personal, educational and nonprofit use is free;
commercial use requires an agreement with the author. The license covers `nebula-forge` itself, not
the Protos you build with it.
