# Nebula

Nebula turns a VPS into a remote development environment driven by Claude, that you use from any
device: your Mac, another computer or your phone. Claude Code runs on the server around the clock;
you talk to it from the Claude app, claude.ai or Claude Desktop, and watch what it builds live in
your browser.

`nebula-forge`, this repository, builds the whole server with Ansible, from a fresh Ubuntu install.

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
| SSH, administration, Ansible | WireGuard only | None |
| code-server of a Proto (`code.<domain>/<proto>/`), Observatory (`nebula.<domain>`) | WireGuard only (their DNS points to `10.8.0.1`) | None |
| Previews (`<name>.<domain>`) | Cloudflare Tunnel, behind Cloudflare Access | Through Cloudflare only |
| Claude | Remote Control (outgoing connection), or SSH through WireGuard | None |

The only port open on the public IP is the UDP port of WireGuard (443 by default). Your Devices (Mac,
phone, other computers) join a private WireGuard network, `10.8.0.0/24`, with the server at
`10.8.0.1`. The tunnel is partial: only that network goes through it.

Ansible always runs from your Mac. The settings and secrets of your installation never go in this
repository: they live in a **private configuration repository** of your own (`nebula-config`), with
the secrets encrypted by Ansible Vault and the Vault password in the macOS Keychain.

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
  the wizard creates a wildcard record on it.
- **Cloudflare Zero Trust**, free plan (the wizard walks you through turning it on).
- **A GitHub account**. Nebula asks you to create a GitHub organization dedicated to your Protos
  (free), and creates a GitHub App there in one click: the server reaches that organization, and the
  accounts you connect yourself later, on the repositories you choose, installed as Protos under the
  name you choose; the session of each Proto reaches only the repository of its Proto.
- **A Claude subscription** (Pro or Max). Remote Control needs a claude.ai login: an API key does not
  do.
- **An S3-compatible object storage** for the backups. The wizard walks you through OVHcloud Object
  Storage; any other S3-compatible storage works.
- Two-factor authentication on all of these accounts, and on your hosting provider and your mailbox.

**A Mac**, to run Ansible. Nebula reads the Vault password from the macOS Keychain, so the
installation runs from macOS only. Install:

```bash
brew install ansible wireguard-tools gh
python3 -m pip install pyyaml
```

**Your Devices**: the [WireGuard](https://www.wireguard.com/install/) app on each of them, and on
your phone the Claude app and the [ntfy](https://ntfy.sh) app.

## Installation

Expect an hour or two for a first installation, mostly waiting for Ansible.

1. **Clone this repository** on your Mac. The wizard creates your configuration repository next to
   it, in `../nebula-config` (set `NEBULA_CONFIG` to choose another path):

   ```bash
   git clone https://github.com/LuckyFox31/Nebula-forge.git nebula-forge
   cd nebula-forge
   ```

2. **Run the installation wizard**, from the root of `nebula-forge`:

   ```bash
   scripts/wizard.sh
   ```

   It walks you through every step that only a human can do, in order, and runs Ansible between
   them:

   1. checks the tools of your Mac and installs the pinned Ansible collections;
   2. creates your private configuration repository from `inventory.example/`, stores the Vault
      password in the Keychain and encrypts `vault.yml`;
   3. asks for your domain, your email and your Devices, and finds the SSH key of your Mac;
   4. reminds you to turn on two-factor authentication everywhere, and DNSSEC on your domain;
   5. has you reinstall the server with Ubuntu 26.04 LTS and your SSH key, then asks for its public
      IP and initial user, and, if your hosting provider filters traffic with a network firewall,
      which rules it needs;
   6. then runs one wizard per service, each of which you can also run alone later:

      | Wizard | What it does |
      |---|---|
      | `scripts/wizard-wireguard.sh` | WireGuard keys of the server and of each Device, bootstrap of the server, tunnels on the Devices |
      | *(base system)* | `site.yml` limited to the base roles: users, firewall, SSH moved to WireGuard, Docker |
      | `scripts/wizard-cloudflare.sh` | Zero Trust, Cloudflare tokens, tunnel, wildcard DNS and Access |
      | `scripts/wizard-code-server.sh` | DNS token of Traefik, password of code-server |
      | `scripts/wizard-github.sh` | organization of the Protos and its GitHub App, development tools |
      | `scripts/wizard-claude.sh` | Claude Code on the server, its claude.ai login, the Nursery and First Light |
      | `scripts/wizard-observatory.sh` | password of the Observatory, its build on the server, first login |
      | `scripts/wizard-monitoring.sh` | ntfy topic of the alerts, subscription on your phone, test alert |
      | `scripts/wizard-backup.sh` | bucket and keys of the backups, restoration of a previous server, first backup and a real restoration |

   7. runs the whole `site.yml`, then `verify.yml`, which checks every promise of Nebula: no TCP port
      on the public IP, SSH through WireGuard only, no container reachable from the Internet, every
      Preview behind Access, Claude, alerts and backups working;
   8. commits your configuration repository. Push it to a **private** repository of your personal
      GitHub account (not the organization of the Protos), for instance:

      ```bash
      gh repo create nebula-config --private --source ../nebula-config --push
      ```

   You can stop the wizard at any time and run it again: what is already in your configuration is
   kept, and a value is never replaced without your confirmation.

3. **Try it from your phone**: `scripts/wizard-phone.sh` walks you through creating a Proto from the
   Nursery, exposing a Preview, watching the hot reload and answering a permission request. Then
   `scripts/wizard-phone-observatory.sh` walks you through driving Nebula from the Observatory: the
   metrics, a Proto and its Claude session, a Preview, the live logs, code-server, cleaning Docker
   and the volumes, and Activity. Last, `scripts/wizard-phone-pulsars.sh` walks you through the
   Pulsars of First Light: a claude Pulsar run now that opens a draft pull request and notifies your
   phone, a shell Pulsar that runs on its schedule, and the switch that pauses them all. Then
   `scripts/wizard-phone-guests.sh` walks you through the Guests, with a second email address of
   yours: a Guest opens the Preview of the Proto you share with it, with the code by email alone,
   but not that of another Proto; it passes MFA on a Proto that requires it; and it loses its access
   alone at the end of its 24 hours. Then `scripts/wizard-phone-configurations.sh` walks you
   through the Configurations: the skills of Matt Pocock installed globally, a Skill of another
   repository on a single Proto, used in its session, then updated after it was modified in place,
   the global CLAUDE.md, an MCP server with its token, used once its session is restarted, and
   permissions.defaultMode, locked. Then `scripts/wizard-phone-isolation.sh` moves a Nebula
   installed before the network isolation of the Protos to it: it applies Ansible, runs
   `nebula proto migrate` and shows its report, checks that a second run of Ansible changes nothing
   and that the verification passes, then that a Preview, its hot reload and a Guest work from your
   phone as before. Then `scripts/wizard-phone-enclosures.sh` moves your Protos into their
   enclosures: it applies Ansible, runs `nebula proto migrate` and shows its report, checks that a
   second run of Ansible changes nothing and that the verification passes, then walks you through
   the enclosures from your phone: the Nursery creates a Proto it cannot see into; its session
   builds a Preview with hot reload, pushes to its repository and removes `node_modules`; its
   code-server opens from the Observatory; a claude Pulsar opens its draft pull request; the session
   reaches nothing of another Proto nor the secrets of the platform; and its privileged compose file
   is refused, with why, until you approve a request of the Nursery in the Observatory. Last,
   `scripts/wizard-phone-github.sh` links the Protos of a Nebula installed before the GitHub
   connections to their repositories (set `nebula_forge_repository` and `nebula_config_repository` in
   your configuration first: `site.yml` refuses to run without), then walks you through them, on a
   second organization of GitHub made for the test: you connect it from your phone on a single
   repository, which installs as a Proto and pushes, while another one stays out of reach; a Proto is
   created in it from the Observatory, then by the Nursery; a repository withdrawn shows in the Inbox,
   and all resumes once it is given back; then you disconnect it, and the cleanup follows.

While Ansible changes SSH, the firewall or WireGuard, keep an SSH session open in another terminal
(`ssh ops@10.8.0.1`). If you ever lock yourself out, the rescue console of your hosting provider gets
you back in.

Keep three things safe outside your Mac: the **Vault password** (in a password manager), your
**configuration repository**, and the **credentials of your object storage**. With them, a new server
becomes your Nebula again.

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
- **Change a setting**: edit your configuration repository, then apply from the root of
  `nebula-forge`. Never change the server by hand: `nebula-forge` is the source of truth.

  ```bash
  ansible-vault edit ../nebula-config/inventory/group_vars/nebula/vault.yml
  ansible-playbook -i ../nebula-config/inventory playbooks/site.yml
  ansible-playbook -i ../nebula-config/inventory playbooks/verify.yml
  ```

- **Backups and restoration**: see [docs/backup-and-restore.md](docs/backup-and-restore.md).

## Configuration reference

[`inventory.example/`](inventory.example/) holds every setting of an installation, each one
commented: `group_vars/nebula/main.yml` for the settings, `group_vars/nebula/vault.yml` for the
secrets, and `group_vars/nebula/cloudflare.yml`, the identifiers that `playbooks/cloudflare.yml`
writes for you (commit it with the rest). The wizard copies it into your configuration repository
and fills it in with you.

Secrets that reach the server are limited tokens only: the Cloudflare tunnel, a DNS-only Cloudflare
token, the private key of the GitHub App of the organization of the Protos (readable by the platform,
never by the enclosure of a Proto, which only gets a one-hour token of its own repository), that of
the GitHub App of each account you connect from the Observatory, kept the same way and never backed
up, the ntfy
topic and the backup credentials. One is wider: the Access token of the Observatory, which invites Guests on the Previews.
Cloudflare scopes it to the whole account, so prefer a Cloudflare account dedicated to Nebula;
`verify.yml` checks that the Access settings of `cloudflare.yml` are intact. The passwords of code-server and of the Observatory never reach it: only their
digests do, readable by `dev` only. The Cloudflare administrator token and the Vault password never
leave your Mac. The `dev` user, which runs Claude, is in the `docker` group and therefore effectively
root on the server: never put production secrets on it.

## Repository layout

| Path | Content |
|---|---|
| `playbooks/` | `bootstrap.yml` (first run, fresh server), `cloudflare.yml` (Cloudflare API, from the Mac), `site.yml` (full configuration), `verify.yml` (checks, changes nothing lasting) |
| `roles/` | one role per responsibility: `base`, `users`, `security`, `wireguard`, `docker`, `traefik`, `cloudflare`, `cloudflared`, `devtools`, `code_server`, `platform_tools`, `claude`, `nebula_cli`, `observatory`, `first_light`, `monitoring`, `backup` |
| `observatory/` | the Observatory: Vue 3 interface and Hono server in TypeScript, built on the server by the `observatory` role. Its tests (Vitest), types and build run in a container: `scripts/observatory-npm.sh run check`; `run demo` shows it on the Mac with sample data. See `observatory/README.md` |
| `scripts/` | the installation wizards and their helpers |
| `inventory.example/` | every setting of an installation, commented |
| `tests/` | tests of the Python filters and scripts: `python3 -m unittest discover tests` |
| `docs/` | user documentation, and the design records (in French) |

## License

Nebula is **source-available**, not open source: it is published under the
[PolyForm Noncommercial License 1.0.0](LICENSE). Personal, educational and nonprofit use is free;
commercial use requires an agreement with the author. The license covers `nebula-forge` itself, not
the Protos you build with it.
