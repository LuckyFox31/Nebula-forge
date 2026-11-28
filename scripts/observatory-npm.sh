#!/usr/bin/env bash
#
# Runs npm on the sources of the Observatory (observatory/), in a throwaway container of the image
# the server builds with (observatory_build_image of the observatory role): no npm install ever runs
# on the workstation of the maintainer. Only the sources are mounted; the dependencies and the build
# stay in the container, the lockfile comes back to the sources.
#
#   scripts/observatory-npm.sh run check          # types, tests (Vitest) and build
#   scripts/observatory-npm.sh test               # tests only
#   scripts/observatory-npm.sh install <package>  # adds a dependency and updates the lockfile
#   scripts/observatory-npm.sh run demo           # demo mode, sample data: http://localhost:5173
#   NEBULA_DEMO_PORT=5174 scripts/observatory-npm.sh run demo   # the same on another port of the Mac
#   NEBULA_DEMO_FIRST_LAUNCH=1 scripts/observatory-npm.sh run demo   # as at the first launch: no GitHub connected
#
# Install scripts of the dependencies never run (--ignore-scripts).

set -euo pipefail

FORGE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE=$(sed -n 's/^observatory_build_image: *//p' "$FORGE/roles/observatory/defaults/main.yml")

if [[ $# -eq 0 ]]; then
  sed -n '3,15p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi

case "$1" in
  install|i|uninstall|update) command=(npm "$@" --ignore-scripts --no-audit --no-fund) ;;
  *) command=(sh -c 'npm ci --ignore-scripts --no-audit --no-fund --loglevel=error && exec npm "$@"' npm "$@") ;;
esac

# node_modules and dist are anonymous volumes: they never land in the sources on the Mac. Docker
# leaves their empty mount points there: removed at the end. The npm cache is kept in a named
# volume, to download each package once.
tty=(); [[ -t 1 ]] && tty=(--tty)
# The demo mode serves the Observatory on this Mac only: published on its loopback, never further.
demo=()
if [[ "$1 ${2:-}" == "run demo" ]]; then
  demo=(--publish "127.0.0.1:${NEBULA_DEMO_PORT:-5173}:5173" --env NEBULA_DEMO_HOST=0.0.0.0)
  [[ -t 0 ]] && demo+=(--interactive)
  [[ -n "${NEBULA_DEMO_FIRST_LAUNCH:-}" ]] && demo+=(--env NEBULA_DEMO_FIRST_LAUNCH=1)
fi
status=0
docker run --rm ${tty[@]+"${tty[@]}"} ${demo[@]+"${demo[@]}"} \
  --volume "$FORGE/observatory:/app" \
  --volume /app/node_modules \
  --volume /app/dist \
  --volume nebula-observatory-npm-cache:/root/.npm \
  --workdir /app \
  "$IMAGE" "${command[@]}" || status=$?
rmdir "$FORGE/observatory/node_modules" "$FORGE/observatory/dist" 2>/dev/null || true
exit "$status"
