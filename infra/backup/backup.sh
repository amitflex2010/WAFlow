#!/bin/sh
# Database and uploaded files into one new folder.  sh infra/backup/backup.sh backups/2026-12-20
# For another Compose project set COMPOSE, for example COMPOSE="docker compose -p name -f file.yml".
set -eu
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
out=${1:?where to put the backup}
[ ! -e "$out/db.dump" ] || { echo "$out already holds a backup."; exit 1; }
umask 077
mkdir -p "$out"
$COMPOSE exec -T postgres pg_dump -U postgres -Fc waflow > "$out/db.dump"
$COMPOSE exec -T api tar -C /data/uploads -czf - . > "$out/uploads.tar.gz"
echo "Saved to $out. Stored tokens can only be read with the same ENCRYPTION_KEY: keep it, separately."
