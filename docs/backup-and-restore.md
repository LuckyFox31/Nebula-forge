# Backups and restoration

Nebula backs itself up every night with [restic](https://restic.net), to a bucket of an S3-compatible
object storage: OVHcloud Object Storage, or any other S3-compatible storage. Everything is encrypted on the server,
with the password of the restic repository, before it leaves. Setting it up: during the installation, or later, in
SSH on the server, `sudo nebula configure backups`, which also replaces the settings of the backups.

## What is backed up

| Backed up | Path on the server |
|---|---|
| The Protos | `/home/dev/protos` |
| The Pulsars of the Protos (their reports are not backed up) | `/home/dev/.config/nebula/pulsars` |
| The Guests, their Protos and the end of their access; restored, the sync recreates them in Cloudflare Access within minutes | `/home/dev/.config/nebula/guests.json` |
| The configuration of Claude (settings, memory, sessions) and the global Skills | `/home/dev/.claude`, `/home/dev/.claude.json` |
| What Nebula knows of the Skills it installed: their source, commit and digest | `/home/dev/.config/nebula/skills.json` |
| The repository on GitHub each Proto is linked to | `/home/dev/.config/nebula/links.json` |
| The GitHub connections, without the keys of their Apps | `/home/dev/.config/nebula/connections.json` |
| The data of the named Docker volumes, in the storage of Docker under userns-remap | `/var/lib/docker/400000.400000/volumes/<volume>/_data` |
| The mark that First Light was created once | `/var/lib/nebula/first-light-created` |
| The witness file, rewritten before each backup | `/var/lib/nebula-backup/witness` |

Left out:

- dependencies and build caches, wherever they are: `node_modules`, `.venv`, `venv`, `__pycache__`,
  `.next`, `.nuxt`, `.svelte-kit`, `.turbo`, `.cache`… (the full list is `backup_excludes` in
  `roles/backup/defaults/main.yml`), and every directory tagged as a cache (`CACHEDIR.TAG`). A Proto
  rebuilds them when it starts;
- anonymous Docker volumes, and named volumes named after a dependency (`shop_node_modules`);
- the claude.ai login of `dev`: the installation logs it in again; by hand, `sudo -iu dev claude auth login --claudeai`;
- the keys of the GitHub Apps of the GitHub connections: after a restoration, Account in the Observatory lists each of
  them as to reconnect, by a new private key of its App or a new App, and its Protos keep their repositories.

The backup runs at 03:00 (server time), and at boot when the server was off at that time. It keeps
the last snapshot of each of the last 7 days, 4 weeks and 6 months. When it fails, your phone gets a
notification through ntfy (`nebula-backup failed`).

A database copied while it runs may restore in an inconsistent state. When the data of a Proto
matters, have the Proto export it to a file in its folder (a dump), which the backup takes along.

## Everyday commands

On the server, as `ops` (`ssh ops@10.8.0.1`, through WireGuard). `nebula-backup restic` runs restic
with the repository and the secrets of Nebula: every restic command works after it.

```bash
sudo nebula-backup restic snapshots                      # list the snapshots
sudo nebula-backup restic ls latest /home/dev/protos     # list what the latest snapshot holds
sudo nebula-backup restore-test                          # restore the witness file and compare it
sudo nebula-backup state                                 # in-service, new or awaiting-restore
sudo systemctl start nebula-backup                       # back up now
journalctl -u nebula-backup                              # read what the backups did
systemctl list-timers nebula-backup                      # when the next backup runs
```

The verification playbook (`playbooks/verify.yml`) runs a backup, checks that dependencies and build
caches are left out, and restores the witness file for real.

## Restore files or a Proto

Restore into a temporary folder first, then put back what you need. Restic restores the full path
under the target: `/home/dev/protos/shop` lands in `/tmp/restore/home/dev/protos/shop`.

```bash
sudo nebula-backup restic snapshots --path /home/dev/protos     # pick a snapshot, or use latest
sudo nebula-backup restic restore latest --target /tmp/restore --include /home/dev/protos/shop
sudo ls -la /tmp/restore/home/dev/protos/shop
```

Then put it back, owned by `dev`, and remove the temporary folder:

```bash
sudo rsync -a /tmp/restore/home/dev/protos/shop/ /home/dev/protos/shop/
sudo chown -R dev:dev /home/dev/protos/shop
sudo rm -rf /tmp/restore
```

Add `--delete` to `rsync` to also remove the files created since the snapshot. Restart the Proto:
its dependencies are installed again.

## Restore a Docker volume

The volume must exist in Docker before its data goes back. As `dev`, in the folder of the Proto:

```bash
docker compose down          # never -v: it would delete the volumes
docker compose create        # creates the volumes, empty when they were missing
```

Then, as `ops`, restore the data of the volume (here `shop_db`) and put it back in place. Restic keeps
the owners of the files, the ones the containers expect:

```bash
sudo nebula-backup restic restore latest --target /tmp/restore --include /var/lib/docker/400000.400000/volumes/shop_db/_data
sudo rsync -a --delete /tmp/restore/var/lib/docker/400000.400000/volumes/shop_db/_data/ /var/lib/docker/400000.400000/volumes/shop_db/_data/
sudo rm -rf /tmp/restore
```

A snapshot of before userns-remap holds the volume in `/var/lib/docker/volumes/shop_db/_data`, its owners
those of before. Remove the empty volume (`docker volume rm shop_db`, as `dev`), restore the data where
Docker kept it then (`--target /` and that path as `--include`), and `nebula proto migrate`, as `dev`,
moves it into the storage of userns-remap, its owners shifted.

Then, as `dev`: `docker compose up -d`.

## Rebuild a lost server

A rebuilt server never backs itself up before it is restored: backed up empty, it would let the
retention forget the backups of the previous server. As long as the repository holds snapshots and
the server was not restored, `nebula-backup` backs nothing up, forgets nothing, and fails, which
notifies your phone every night (`sudo nebula-backup state` prints `awaiting-restore`).

1. Reinstall the server, then install it again (see the README): with your Recovery Kit, the assistant takes the
   bucket, its keys and the password of the backups back from it; without one, answer that the bucket holds the
   backups of a previous installation, and type the password of the backups.
2. At the end of the installation, the assistant lists the snapshots and restores the one you pick (the latest, by
   default) in place: the Protos and the configuration of Claude. It then applies the configuration of Claude and of
   the nebula CLI again, and starts the Claude session of each Proto. The installation created First Light again: if
   you had removed it, the assistant offers to remove it again.
3. A snapshot of before userns-remap gives the Protos back to `dev`: `nebula proto migrate`, as `dev`,
   gives them to the root of the containers again. For each Proto, restore its Docker volumes as above,
   then start it, as `dev` (its Previews come back with it):

   ```bash
   cd ~/protos/shop && docker compose up -d
   ```

4. Run the Checkup, `sudo nebula doctor`.

Declined at the installation, the restoration is offered again by `sudo nebula configure backups`, as long as the
server awaits it. By hand, on the server as `ops`, it reads:

```bash
sudo nebula-backup restic snapshots                       # pick a snapshot
sudo -u dev env XDG_RUNTIME_DIR=/run/user/$(id -u dev) systemctl --user stop 'claude-rc@*'
sudo nebula-backup restore <snapshot>                     # or: latest
```

Then start the session of each Proto again, as `dev`; the settings of Claude that Nebula enforces come back at the next
application of the base (`sudo nebula configure backups` restores and applies them in one go):

```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u)                 # once per shell, after sudo -iu dev
systemctl --user enable --now claude-rc@shop
```

To give the old backups up instead, and back the new server up from now on:
`sudo nebula-backup start-fresh`. The retention forgets them over the following months.

A server already in service before this check came is in the same state, with nothing to restore:
run `sudo nebula-backup start-fresh` once on it, or `sudo nebula configure backups`, which asks.

restic restores the numeric owners of the files. Should `dev` have another user id on the new server,
give the restored files back with `sudo chown -R dev:dev /home/dev/protos /home/dev/.claude
/home/dev/.claude.json`, minding the files a Proto's containers need under another owner.

## Restore without the server, from another computer

The backups only need the repository, its password and the keys of the bucket: the server is not
needed. Read the values from your Recovery Kit, on that computer (`nebula_backup_repository`,
`nebula_backup_region`, `nebula_backup_password`, `nebula_backup_access_key_id` and `nebula_backup_secret_access_key`
of its `settings`):

```bash
gpg --decrypt nebula-recovery-kit-<domain>-<date>.asc | less    # asks for the passphrase of the kit
```

Then, with restic installed (`brew install restic`, `sudo apt install restic`):

```bash
export RESTIC_REPOSITORY='s3:https://s3.<region>.io.cloud.ovh.net/<bucket>'
export AWS_DEFAULT_REGION='<region>'
read -rs RESTIC_PASSWORD && export RESTIC_PASSWORD               # nebula_backup_password
read -rs AWS_ACCESS_KEY_ID && export AWS_ACCESS_KEY_ID           # nebula_backup_access_key_id
read -rs AWS_SECRET_ACCESS_KEY && export AWS_SECRET_ACCESS_KEY   # nebula_backup_secret_access_key
restic snapshots
restic restore latest --target ~/nebula-restore --include /home/dev/protos/shop
```

Without the password of the restic repository, the backups cannot be read by anyone: keep your Recovery Kit and its
passphrase somewhere safe outside the server, or at least the password of the backups.
