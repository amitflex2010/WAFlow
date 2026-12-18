#!/bin/sh
# Runs once, on an empty data volume.
# waflow_owner owns the schema and runs migrations. waflow_app is what the
# application connects as: not a superuser, no BYPASSRLS, owns nothing.
set -eu

psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
  -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" <<'SQL'
CREATE ROLE waflow_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE waflow_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE waflow OWNER waflow_owner;
CREATE DATABASE waflow_test OWNER waflow_owner;
SQL

# pgvector is not a trusted extension, so only the superuser can create it.
for db in waflow waflow_test; do
  psql -v ON_ERROR_STOP=1 -U postgres -d "$db" <<SQL
REVOKE CONNECT ON DATABASE $db FROM PUBLIC;
GRANT CONNECT ON DATABASE $db TO waflow_owner, waflow_app;
ALTER SCHEMA public OWNER TO waflow_owner;
GRANT USAGE ON SCHEMA public TO waflow_app;
CREATE EXTENSION vector;
CREATE EXTENSION btree_gist;
SQL
done
