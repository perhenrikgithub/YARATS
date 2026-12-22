#!/bin/sh
# Update YARATS on the server, or start it the first time:
#
#   deploy/update.sh            pull the code, back up, rebuild, restart
#   deploy/update.sh --no-pull  the same with the code as it is (a change made on the server)
#
# Run in the repository's folder on the server, as a user who may use docker. The database
# is migrated by the site itself when it starts (Alembic); the backup just before is the
# way back if an update goes wrong (docs/deploy.md: Restoring).
set -eu
cd "$(dirname "$0")/.."

[ -f .env ] || { echo "No .env: cp deploy/env.example .env and fill it in" >&2; exit 1; }

if [ "${1:-}" != "--no-pull" ]; then
  git pull --ff-only
fi
YARATS_VERSION="$(git describe --always --dirty --tags 2>/dev/null || echo unknown)"
export YARATS_VERSION
echo "Version: $YARATS_VERSION"

if docker compose ps --status running --services 2>/dev/null | grep -qx app; then
  echo "Backing up before the update..."
  docker compose exec -T backup yarats-web --data /data backup --to /backup \
    || docker compose run --rm --no-deps backup yarats-web --data /data backup --to /backup
fi

docker compose build --pull
docker compose up -d --remove-orphans
# Caddy reads its Caddyfile and certificate only when it starts, and `up` leaves a running
# Caddy alone when only those files changed.
docker compose restart caddy
docker image prune -f >/dev/null

echo "Waiting for the site..."
for _ in $(seq 1 30); do
  if [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q app)")" = healthy ]; then
    docker compose ps
    echo "Up: https://$(grep '^YARATS_DOMAIN=' .env | cut -d= -f2)/"
    exit 0
  fi
  sleep 2
done
echo "The site didn't become healthy in a minute. Its log:" >&2
docker compose logs --tail 50 app >&2
exit 1
