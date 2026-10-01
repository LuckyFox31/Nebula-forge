# First Light

First Light is the example Proto that Nebula created once, at its installation, to show how a Proto
works and to check the whole chain: a folder, its containers, its Preview and its Claude session.
It is only an example: delete it whenever you like, Nebula never creates it again.

## How it works

- `docker-compose.yml` runs everything the Proto needs in its own container: here, a Debian image
  with Python and a small dev server, `dev-server.py`.
- The dev server serves `site/`. Save a file there, and the open page reloads by itself.
- `nebula proto expose first-light web` made it a Preview, behind Cloudflare Access: see
  `nebula proto list`. The generated `compose.override.yml` holds the exposure; never edit it.
- Its Claude session, `first-light` in the Claude app, works in this folder: ask it to change the
  page, and watch the Preview.
- It is a local git repository, without a repository on GitHub.

Start or restart it with `docker compose up --detach`, stop it with `docker compose down`.

## Delete it

From a terminal on the server, as dev:

```sh
cd ~/protos/first-light && docker compose down
systemctl --user disable --now claude-rc@first-light
rm -rf ~/protos/first-light
```
