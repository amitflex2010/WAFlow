#!/bin/sh
# Put a backup in place of the database and files.  sh infra/backup/restore.sh backups/2026-12-20 --replace
# Everything now in this stack's database is lost. Without --replace it only restores into an empty one.
set -eu
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
from=${1:?the backup folder}
[ -s "$from/db.dump" ] && [ -s "$from/uploads.tar.gz" ] || { echo "No complete backup in $from."; exit 1; }

sql() { $COMPOSE exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres -d "$1" -tAc "$2"; }

$COMPOSE up -d --wait postgres redis
if [ "$(sql waflow "select to_regclass('public.tenants') is not null")" = t ] \
  && [ "$(sql waflow "select count(*) from tenants")" != 0 ] && [ "${2:-}" != --replace ]; then
  echo "This database holds businesses. Add --replace to overwrite it."
  exit 1
fi
$COMPOSE stop api worker
sql postgres "drop database waflow with (force)"
sql postgres "create database waflow owner waflow_owner"
sql postgres "revoke connect on database waflow from public"
sql postgres "grant connect on database waflow to waflow_owner, waflow_app"
$COMPOSE exec -T postgres pg_restore -U postgres -d waflow --exit-on-error < "$from/db.dump"
sql waflow "alter schema public owner to waflow_owner"
sql waflow "grant usage on schema public to waflow_app"
$COMPOSE run --rm -T --no-deps api tar -C /data/uploads -xzf - < "$from/uploads.tar.gz"
$COMPOSE up -d --wait
echo "Restored from $from."
