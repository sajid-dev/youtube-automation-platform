#!/bin/sh
# First-start initialization (runs once, on an empty data volume, as the postgres superuser).
# Creates two least-privilege roles, each owning only its own database:
#   - N8N_DB_USER    -> N8N_DB_NAME    (n8n internal tables)
#   - YTAUTO_DB_USER -> YTAUTO_DB_NAME (application state)
# Neither role can connect to the other's database. Idempotent: safe to re-run.
set -eu

: "${N8N_DB_NAME:?}" "${N8N_DB_USER:?}" "${N8N_DB_PASSWORD:?}"
: "${YTAUTO_DB_NAME:?}" "${YTAUTO_DB_USER:?}" "${YTAUTO_DB_PASSWORD:?}"

psql_su() {
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" "$@"
}

create_role_and_db() {
  role="$1"; password="$2"; db="$3"
  psql_su --dbname postgres -v role="$role" -v password="$password" -v db="$db" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'role', :'password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
SELECT format('ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'role', :'password') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'db', :'role')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT, CREATE, TEMPORARY ON DATABASE %I TO %I', :'db', :'role') \gexec
SQL
}

create_role_and_db "$N8N_DB_USER" "$N8N_DB_PASSWORD" "$N8N_DB_NAME"
create_role_and_db "$YTAUTO_DB_USER" "$YTAUTO_DB_PASSWORD" "$YTAUTO_DB_NAME"

# pg_trgm powers topic duplicate detection; created here as superuser so migrations can rely on it.
psql_su --dbname "$YTAUTO_DB_NAME" -c 'CREATE EXTENSION IF NOT EXISTS pg_trgm;'
# pgvector stores topic embeddings; it is not a trusted extension, so the superuser creates it here
# (scripts/setup-extensions.sh does the same on a volume created before pgvector was added).
psql_su --dbname "$YTAUTO_DB_NAME" -c 'CREATE EXTENSION IF NOT EXISTS vector;'

echo "init: databases '$N8N_DB_NAME' and '$YTAUTO_DB_NAME' ready"
